"""Split a preserved spread only on request. Keep its PDF number on both sheets."""
from __future__ import annotations

from PIL import Image


def is_sheet(block):
    page = block["source_page"]
    return (block["type"] == "image" and not block.get("text") and
            block.get("src") in {f"page-{page}.jpg", f"page-{page}-left.png", f"page-{page}-right.png"})


def ordered(chapters, direction):
    """Direction changes only swap the two adjacent halves of the same PDF page."""
    output = []
    first, second = ("right", "left") if direction == "rtl" else ("left", "right")
    for chapter in chapters:
        rows = chapter["blocks"][:]
        for i, b in enumerate(rows[:-1]):
            page = b["source_page"]
            other = rows[i + 1]
            if (other["source_page"] == page and b.get("src") == f"page-{page}-{second}.png"
                    and other.get("src") == f"page-{page}-{first}.png"):
                rows[i], rows[i + 1] = other, b
        output.append(dict(chapter, blocks=rows))
    return output


def split(book, pages, directory, destination, percent=50):
    from backend.epub import is_rtl_language, page_edition

    number = pages[0]
    full = f"page-{number}.jpg"
    if len(pages) != 1 or not page_edition(book["chapters"]) or not any(
            b.get("src") == full for c in book["chapters"] for b in c["blocks"]):
        raise ValueError("Split a full sheet in an illustrated book. Keep the full page for other layouts.")
    if book["settings"].get("cover_page") == number and book.get("cover", {}).get("source") == "pdf":
        raise ValueError("Choose another cover before splitting this page.")
    direction = book["settings"].get("page_direction", "auto")
    if direction == "auto":
        direction = book.get("page_progression") or ("rtl" if is_rtl_language(book["metadata"]["language"]) else "ltr")
    rows = []
    with Image.open(directory / "assets" / full) as sheet:
        if sheet.width <= sheet.height:
            raise ValueError("Choose a landscape spread to split into two pages.")
        destination.mkdir()
        middle = max(1, min(sheet.width - 1, sheet.width * percent // 100))
        for side, x, end in [("left", 0, middle), ("right", middle, sheet.width)]:
            name = f"page-{number}-{side}.png"
            sheet.crop((x, 0, end, sheet.height)).save(destination / name)
            rows.append(dict(type="image", text="", id=side, source_page=number, src=name,
                             alt=f"PDF page {number}, {side} half"))
    if direction == "rtl":
        rows.reverse()
    return {"chapters": [{"blocks": rows}], "warnings": [
        dict(code="split_spread", severity="info", pages=pages,
             message="This spread is shown on two screens. Retry with the original image to join it again.")]}
