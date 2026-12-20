"""Synthetic image-layer folios, including imperfect OCR and chapter openings."""
from uuid import uuid4
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend.epub import build_epub
from backend.extract import extract_document
from backend.models import Settings
from backend.scan_margins import mark_scan_margins


def line(text, left, right, top=12, size=10):
    return {"text": text, "bbox": (left, top, right, top + size), "size": size}


def sheet(n, *margin, body_start=52, **flags):
    body = [line(text, 42, 342, body_start + i * 14) for i, text in enumerate((
        "The orchard is quiet in the early morning.",
        "Our neighbours leave two baskets on the path.",
        "Later on we will bring them back full of pears.",
    ))]
    return {"number": n, "page_image": True, "width": 400, "height": 600,
            "lines": [*margin, *body], **flags}


def numbered(n, label, title="Orchard maps"):
    if n % 2:
        # Extraction order can differ from the visual order of a row.
        return sheet(n, line(label, 346, 375), line(title, 218, 330, top=11))
    return sheet(n, line(f"{label} — {title}", 25, 202))


def marked(page):
    return [item for item in page["lines"] if item.get("_scan_margin")]


def test_alternating_headers_and_chapter_footers_keep_the_original_text():
    pages = [
        numbered(11, "107"),
        numbered(12, "108", "Map of th3 orchard"),
        numbered(13, "1 09"),
        numbered(14, "110"),
        numbered(15, "11]"),
        numbered(16, "112", "New planting"),
        sheet(17, line("1I3", 349, 375, top=576), body_start=510),
    ]
    original = [[item["text"] for item in page["lines"]] for page in pages]
    mark_scan_margins(pages)
    for page, text in zip(pages, original):
        assert marked(page) == page["lines"][:-3]
        assert [item["text"] for item in page["lines"]] == text


def test_roman_numerals_with_merged_strokes_require_a_matching_title():
    pages = [numbered(i, label) for i, label in enumerate(
        ["xiii", "xiv", "xv", "xvi", "xvil", "xvm", "—_ xix"], 41)]
    pages += [numbered(48, "xxi"), numbered(49, "xxl", "Unrelated item")]
    mark_scan_margins(pages)
    for page in pages[:7]:
        assert marked(page) == page["lines"][:-3]
    assert not marked(pages[7])  # A valid but conflicting roman numeral.
    assert not marked(pages[8])  # A possible OCR correction with no matching title.


def test_offset_requires_three_distinct_nearby_confirmations():
    pages = [numbered(9, "39"), numbered(10, "40"), numbered(11, "4]"),
             numbered(12, "77"), numbered(49, "79")]
    mark_scan_margins(pages)
    assert not any(marked(page) for page in pages)


@pytest.mark.parametrize("page", [
    sheet(7, line("Orchard maps", 218, 330)),  # No folio.
    sheet(7, line("Chapter 37", 230, 375)),
    sheet(7, line("Orchard maps 37", 225, 375, size=16)),  # Display type.
    sheet(7, line("Orchard maps 37", 225, 375), body_start=164),
    sheet(7, line("37 seeds were planted.", 25, 195)),
    sheet(7, line("37 seeds were planted", 25, 195), body_start=24),
    sheet(7, line("37 records from 2024", 25, 195)),
    sheet(7, line("Orchard maps 37", 110, 290)),  # Centered.
    sheet(7, line("Next entry", 225, 320, 576), line("37", 346, 375, 576), body_start=510),
    numbered(7, "38"),
    numbered(7, "3]"),  # An OCR lookalike which does not match the expected digit.
    dict(numbered(7, "37"), page_image=False),
    dict(numbered(7, "37"), illustrated=True),
    dict(numbered(7, "37"), contents_heading=True),
    dict(numbered(7, "37"), index_heading=True),
    dict(numbered(7, "37"), lines=[line("Orchard maps 37", 225, 375),
                                  line("East", 35, 85, 52), line("West", 220, 270, 52)]),
])
def test_keep_content_even_next_to_verified_running_rows(page):
    confirmations = [numbered(n, str(n + 30)) for n in [4, 5, 6]]
    mark_scan_margins([*confirmations, page])
    assert all(marked(p) for p in confirmations)
    assert not marked(page)


@pytest.mark.parametrize("remove", [True, False])
def test_scan_cleanup_setting_reaches_blocks_and_epub(tmp_path, remove):
    headers = ["48 Apricot Orchard", "Plum Orchard 49", "50 Pear Orchard", "Peach Orchard 5]"]
    with fitz.open() as pdf:
        paper = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 16, 16), False)
        paper.clear_with(253)
        for i, header in enumerate(headers):
            page = pdf.new_page(width=400, height=600)
            page.insert_image(page.rect, pixmap=paper, keep_proportion=False)
            page.insert_text((280 if i % 2 else 32, 22), header, fontsize=10)
            page.insert_text((40, 65), f"A basket from tree {i + 1} was left by the gate.", fontsize=10)
            page.insert_text((40, 79), "The workers had already returned from the market.", fontsize=10)
            page.insert_text((40, 93), "We collected the fruit before the frost set in.", fontsize=10)
        pdf.save(tmp_path / "source.pdf")
    settings = Settings(ocr="off", cover_page=None, remove_headers=remove).model_dump()
    book = extract_document(str(tmp_path / "source.pdf"), str(tmp_path / "assets"), settings)
    blocks = " ".join(b["text"] for chapter in book["chapters"] for b in chapter["blocks"])
    path = build_epub(dict(book, id=uuid4().hex, settings=settings), tmp_path, tmp_path / "sample.epub")
    with ZipFile(path) as archive:
        chapter = archive.read("EPUB/chapter-1.xhtml").decode()
    for output in (blocks, chapter):
        assert output.count("Orchard") == (0 if remove else len(headers))
        assert output.count("basket from tree") == len(headers)
