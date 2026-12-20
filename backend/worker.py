"""A separate process isolates MuPDF work from the web server's threads."""
from __future__ import annotations

import shutil
import sys
import traceback
import uuid
from pathlib import Path

from backend import editions, export_assets
from backend.storage import book_dir, read_book, save_book, tool_path


def extract(book_id, auto_export=False):
    book = read_book(book_id)
    book.update(status="processing", stage="Reading your PDF", progress=4, error=None)
    save_book(book)
    staged = editions.stage(book)
    try:
        candidate = _extract_candidate(book.copy(), staged / "assets")
        format_ = "both" if tool_path("kepubify") else "epub"
        if auto_export and book.get("chapters"):
            # Keep the last saved edition intact until both requested formats
            # are safe to download. Publish job progress separately.
            def progress(state):
                book.update(status="exporting", stage=state["stage"], progress=state["progress"])
                save_book(book)
            prepare_exports(candidate, staged, format_, progress)
        elif auto_export:
            candidate.update(status="exporting", stage="Preparing your downloads", progress=10)
        editions.publish(book, candidate, staged)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    if auto_export and not book.get("chapters"):
        # First imports have no edition to restore. Keep editable chapters
        # and a successful EPUB even if the KEPUB transformation fails.
        export(book_id, format_)


def _extract_candidate(book, temporary_assets, *, progress_path=None):
    from backend.extract import extract_document
    from backend.models import BookUpdate, Metadata

    directory = book_dir(book["id"])
    temporary_assets.mkdir()
    result = extract_document(str(directory / "source.pdf"), str(temporary_assets), book["settings"],
                              str(progress_path or directory / "progress.json"), source_name=book["filename"])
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
    book.update(result)
    book["extraction_revision"] = uuid.uuid4().hex
    book.pop("previous_settings", None)
    book.update(status="ready", stage="Ready to review", progress=100, exports={}, error=None,
                validation={"status": "not_run", "engine": "", "messages": []})
    return book


def export(book_id, format_):
    prepare_exports(read_book(book_id), book_dir(book_id), format_, save_book)


@export_assets.verification_session()
def prepare_exports(book, directory, format_, progress=None):
    """Build into the provided edition directory without publishing it."""
    from backend.epub import build_epub, build_kepub, validate_epub
    from backend import fidelity

    def report():
        if progress:
            progress(book)

    book_id = book["id"]
    book["settings"].setdefault("export_quality", "balanced")
    book["exports"] = {}
    book.update(status="exporting", stage="Typesetting your ebook", progress=20, error=None)
    report()
    destination = directory / "exports"
    destination.mkdir(exist_ok=True)
    epub = destination / "book.epub"
    build_epub(book, directory, epub)
    book.update(stage="Checking EPUB standards", progress=55)
    report()
    validation = validate_epub(epub)
    book["validation"] = validation
    report()
    if validation["status"] != "passed":
        raise ValueError("The ebook did not pass validation. Review the validation report before exporting again.")
    try:
        validation["content"] = {"epub": fidelity.verify(book, directory, epub)}
    except fidelity.Mismatch as exc:
        validation["status"] = "failed"
        validation["messages"].append(str(exc))
        report()
        raise ValueError("EPUB content check failed. " + str(exc)) from exc
    book.setdefault("exports", {})["epub"] = f"/api/books/{book_id}/download/epub"
    report()
    if format_ in ("kepub", "both"):
        book.update(stage="Preparing KEPUB reading features", progress=80)
        report()
        kobo_report = {}
        try:
            kepub = destination / "book.kepub.epub"
            build_kepub(epub, kepub, report=kobo_report)
            validation["content"]["kepub"] = fidelity.verify(book, directory, kepub)
        except ValueError as exc:
            if isinstance(exc, fidelity.Mismatch):
                kobo_report.setdefault("messages", []).append(str(exc))
            book["validation"] = {"status": "failed", "content": validation["content"], "engine": kobo_report.get("engine", "KEPUB checks"),
                                  "messages": ["EPUB passed. KEPUB export needs attention."] + kobo_report.get("messages", [str(exc)])}
            report()
            raise
        book["validation"] = {"status": "passed", "engine": validation["engine"], "content": validation["content"],
                              "messages": ["EPUB:"] + validation["messages"] + ["KEPUB:"] + kobo_report["messages"]}
        book["exports"]["kepub"] = f"/api/books/{book_id}/download/kepub"
    book.update(status="ready", stage="Your ebook is ready", progress=100, error=None)
    report()
    return book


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
        editions.recover(book)
        editions.revert_request(book)
        book.update(status="ready" if book.get("chapters") else "error", stage="Needs your attention", progress=0,
                    error=str(exc) if isinstance(exc, ValueError) else "Processing stopped unexpectedly. Try another mode or a smaller page range; details are in the local job log.")
        save_book(book)
        traceback.print_exc()
        sys.exit(1)
    finally:
        (book_dir(book_id) / "progress.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
