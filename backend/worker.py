"""A separate process isolates MuPDF work from the web server's threads."""
from __future__ import annotations

import json
import shutil
import sys
import traceback
import uuid
from pathlib import Path

from backend.storage import atomic_json, book_dir, read_book, save_book


def extract(book_id, auto_export=False):
    from backend.extract import extract_document
    from backend.models import BookUpdate, Metadata

    directory = book_dir(book_id)
    book = read_book(book_id)
    book.update(status="processing", stage="Reading your PDF", progress=4, error=None)
    save_book(book)
    temporary_assets = directory / "assets-next"
    shutil.rmtree(temporary_assets, ignore_errors=True)
    temporary_assets.mkdir()
    result = extract_document(str(directory / "source.pdf"), str(temporary_assets), book["settings"], str(directory / "progress.json"), source_name=book["filename"])
    # Validate engine output with the same schema used by the editor.
    validated = BookUpdate(chapters=result["chapters"])
    result["chapters"] = [chapter.model_dump(exclude_none=True) for chapter in validated.chapters]
    metadata = result.pop("metadata", {})
    if not book.get("metadata_edited"):
        defaults = book["metadata"].copy()
        defaults.update({key: value for key, value in metadata.items() if key in defaults and value})
        if defaults["title"] in ("source", "Untitled", "Untitled book"):
            defaults["title"] = Path(book["filename"]).stem
        try:
            book["metadata"] = Metadata(**defaults).model_dump()
        except ValueError:
            defaults["language"] = "en"
            book["metadata"] = Metadata(**defaults).model_dump()
    # Online covers are an editorial choice, independent of PDF extraction settings.
    extracted_cover = temporary_assets / "cover.jpg"
    if extracted_cover.is_file():
        shutil.copyfile(extracted_cover, temporary_assets / "pdf-cover.jpg")
    if book.get("cover", {}).get("source") in {"openlibrary", "google", "upload"}:
        chosen_cover = directory / "custom-cover.jpg"
        if not chosen_cover.is_file():
            raise ValueError("Your selected cover image is missing. Restore the PDF cover or choose a cover again.")
        shutil.copyfile(chosen_cover, extracted_cover)
    else:
        page = book["settings"].get("cover_page")
        book["cover"] = {"source": "pdf", "page": page} if page else {"source": "none"}
    # Replace derived assets only after successful extraction; a failure retains prior edits.
    shutil.rmtree(directory / "assets", ignore_errors=True)
    temporary_assets.rename(directory / "assets")
    book.update(result)
    book["extraction_revision"] = uuid.uuid4().hex
    book.pop("previous_settings", None)
    book.update(status="ready", stage="Ready to review", progress=100, exports={}, error=None,
                validation={"status": "not_run", "engine": "", "messages": []})
    # Fresh extraction evidence supersedes the last standalone metadata scan.
    # Clear it before publishing ready, while new scans are still blocked.
    for filename in ("metadata-scan.json", "metadata-scan-progress.json", "metadata-scan-result.json"):
        (directory / filename).unlink(missing_ok=True)
    if auto_export:
        book.update(status="exporting", stage="Preparing your downloads", progress=10)
    save_book(book)
    if auto_export:
        from backend.storage import tool_path
        export(book_id, "both" if tool_path("kepubify") else "epub")


def export(book_id, format_):
    from backend.epub import build_epub, build_kepub, validate_epub

    directory = book_dir(book_id)
    book = read_book(book_id)
    book.update(status="exporting", stage="Typesetting your ebook", progress=20, error=None)
    save_book(book)
    destination = directory / "exports"
    destination.mkdir(exist_ok=True)
    epub = destination / "book.epub"
    build_epub(book, directory, epub)
    book.update(stage="Checking EPUB standards", progress=55)
    save_book(book)
    validation = validate_epub(epub)
    book["validation"] = validation
    save_book(book)
    if validation["status"] != "passed":
        raise ValueError("The ebook did not pass validation. Review the validation report before exporting again.")
    book.setdefault("exports", {})["epub"] = f"/api/books/{book_id}/download/epub"
    save_book(book)
    if format_ in ("kepub", "both"):
        book.update(stage="Preparing KEPUB reading features", progress=80)
        save_book(book)
        kobo_report = {}
        try:
            build_kepub(epub, destination / "book.kepub.epub", report=kobo_report)
        except ValueError as exc:
            book["validation"] = {"status": "failed", "engine": kobo_report.get("engine", "KEPUB checks"),
                                  "messages": ["EPUB passed. KEPUB export needs attention."] + kobo_report.get("messages", [str(exc)])}
            save_book(book)
            raise
        book["validation"] = {"status": "passed", "engine": validation["engine"],
                              "messages": ["EPUB:"] + validation["messages"] + ["KEPUB:"] + kobo_report["messages"]}
        book["exports"]["kepub"] = f"/api/books/{book_id}/download/kepub"
    book.update(status="ready", stage="Your ebook is ready", progress=100, error=None)
    save_book(book)


def main():
    book_id, action = sys.argv[1:3]
    try:
        if action == "extract":
            extract(book_id, auto_export="auto-export" in sys.argv[3:])
        elif action == "export":
            export(book_id, sys.argv[3])
        else:
            raise ValueError("Unknown operation")
    except Exception as exc:
        book = read_book(book_id)
        if book.get("previous_settings"):
            book["settings"] = book.pop("previous_settings")
        book.update(status="ready" if book.get("chapters") else "error", stage="Needs your attention", progress=0,
                    error=str(exc) if isinstance(exc, ValueError) else "Processing stopped unexpectedly. Try another mode or a smaller page range; details are in the local job log.")
        save_book(book)
        traceback.print_exc()
        sys.exit(1)
    finally:
        (book_dir(book_id) / "progress.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
