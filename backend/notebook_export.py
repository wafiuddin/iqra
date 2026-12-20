"""Build a separate, text-only reading notebook from saved selections."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from backend import worker


def _location(entry):
    page, end = entry["page"], entry["end_page"]
    label = f"PDF page {page}" if page == end else f"PDF pages {page}–{end}"
    if entry.get("side"):
        label += f" · {entry['side']} half"
    return "Bookmark · " + label if entry["kind"] == "bookmark" else label


def _source_credit(book):
    name = book["metadata"].get("author")
    if not name:
        return ""
    credit = (book.get("metadata_detection") or {}).get("author") or {}
    role = credit.get("role") if credit.get("value") == name else None
    label = {"editor": "Editor", "compiler": "Compiler"}.get(role, "Author")
    return f"{name} · {label}"


def _chapter(book, rows, index):
    first = rows[0]
    blocks = []

    def add(entry, kind, text, **extra):
        blocks.append(dict(id=f"b{index}-{len(blocks) + 1}", type=kind, text=text, source_page=entry["page"], **extra))

    add(first, "heading", first["chapter_title"], level=1)
    if index == 1:
        # Keep the attribution on the opening selected page. A standalone
        # frontispiece would take that page's navigation anchor.
        source = book["metadata"]["title"]
        if source.split() != first["chapter_title"].split():
            add(first, "paragraph", source, runs=[dict(text=source, italic=True)])
        if credit := _source_credit(book):
            add(first, "paragraph", credit)
    for row in rows:
        add(row, "heading", _location(row), level=2, source_end_page=row["end_page"])
        if row["kind"] == "passage":
            add(row, "quote", row["quote"])
        if row["note"]:
            # Raw newlines in XHTML collapse into ordinary spaces.
            for line in row["note"].split("\n"):
                add(row, "paragraph", line)
    return dict(id=f"c{index}", title=first["chapter_title"], source_page=first["page"], blocks=blocks)


def _chapters(book, entries):
    # Stable sort keeps the reader's order for two selections on one page.
    # Two chapters may have the same printed title.
    groups = {}
    for entry in sorted(entries, key=lambda item: item["page"]):
        groups.setdefault(entry["chapter_id"], []).append(entry)
    return [_chapter(book, rows, i) for i, rows in enumerate(groups.values(), 1)]


def export_bytes(book: dict, entries: list[dict], format_: str) -> bytes:
    """Package a validated snapshot without opening or changing the source project."""
    if format_ not in ("epub", "kepub"):
        raise ValueError("Choose EPUB or KEPUB for your reading notes.")
    if not entries:
        raise ValueError("Save a passage or bookmark before exporting your reading notes.")

    metadata = book["metadata"]
    settings = book.get("settings") or {}
    notebook = {
        "id": uuid4().hex,
        "publication_type": "notebook",
        "metadata": {"title": "Reading notes · " + metadata["title"], "author": "",
                     "language": metadata.get("language") or "en"},
        "settings": {"cover_page": None, "paragraph_spacing": "spaced", "alignment": "left",
                     "font_family": settings.get("font_family", "serif"),
                     "export_quality": settings.get("export_quality", "balanced"),
                     "line_height": settings.get("line_height", 1.55),
                     "page_direction": settings.get("page_direction", "auto")},
        "page_progression": book.get("page_progression"),
        "chapters": _chapters(book, entries),
    }
    with TemporaryDirectory(prefix="iqra-notebook-") as temporary:
        directory = Path(temporary)
        # This runs the same standards and saved-content checks as a book.
        worker.prepare_exports(notebook, directory, format_)
        filename = "book.kepub.epub" if format_ == "kepub" else "book.epub"
        return (directory / "exports" / filename).read_bytes()
