"""Printed contents without PDF bookmarks or annotation destinations."""
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import pytest

from backend.contents_matching import match_printed_contents
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Settings
from backend.storage import tool_path


ROWS = [("Before sailing", "v"), ("Across the\nnorthern waters", "1"), ("Safe harbour", "3")]
PAGES = [("BEFORE SAILING", "v"), ("Across the\nnorthern waters", None), ("", "2"), ("Safe harbour", None)]


def printed_contents(path, rows=ROWS, pages=PAGES, bookmarks=None, per_sheet=10):
    with pymupdf.open() as doc:
        contents = doc.new_page(width=500, height=700)
        contents.insert_text((55, 80), "Contents", fontsize=22)
        for index, (title, label) in enumerate(rows):
            if index and index % per_sheet == 0:
                contents = doc.new_page(width=500, height=700)
            y = 145 + (index % per_sheet) * 48
            contents.insert_text((55, y), title, fontsize=11)
            contents.insert_text((435, y), label, fontsize=11)
        for title, folio in pages:
            page = doc.new_page(width=500, height=700)
            if title:
                page.insert_text((55, 125), title, fontsize=22)
            page.insert_text((55, 230), "The sails filled with wind and the last light faded from the bay.", fontsize=11)
            if folio:
                page.insert_text((245, 665), folio, fontsize=9)
        if bookmarks:
            doc.set_toc(bookmarks)
        doc.save(path)


def convert(tmp_path, rows=ROWS, pages=PAGES, bookmarks=None, per_sheet=10, **options):
    source = tmp_path / "contents.pdf"
    printed_contents(source, rows, pages, bookmarks, per_sheet)
    settings = Settings(cover_page=None, **options).model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings)
    entries = [b for c in result["chapters"] for b in c["blocks"] if b["type"] == "toc-entry"]
    assert [(b["text"], b["page_label"]) for b in entries] == [(t.replace("\n", " "), p) for t, p in rows]
    warnings = [w["pages"] for w in result["warnings"] if w["code"] == "contents_unlinked"]
    return dict(result, id=uuid.uuid4().hex, settings=settings), [b.get("target_page") for b in entries], warnings


@pytest.mark.parametrize("end_page, expected", [(5, [2, 3, 5]), (3, [2, None, None])])
def test_printed_folio_or_ordered_offset_is_required_in_both_books(tmp_path, end_page, expected):
    book, targets, warnings = convert(tmp_path, end_page=end_page)
    assert targets == expected
    assert warnings == ([[1]] if None in expected else [])
    epub = build_epub(book, tmp_path, tmp_path / "book.epub")
    files = [epub]
    if tool_path("kepubify"):
        files.append(build_kepub(epub, tmp_path / "book.kepub.epub"))
    for path in files:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            toc = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            rows = toc.findall('.//*[@class="toc-row"]')
            assert ["".join(r.find('.//*[@class="toc-page"]').itertext()).strip() for r in rows] == ["v", "1", "3"]
            assert [int(r.get("href").split("#page-")[1]) if r.get("href") else None for r in rows] == expected


def test_duplicate_titles_conflicting_folios_and_ambiguous_bookmarks_are_unlinked(tmp_path):
    rows = ROWS + [("The return", "4"), ("Afterword", "5"), ("Afterword", "6"), ("Colophon", "7")]
    pages = PAGES + [("The return", "9"), ("Afterword", "5"), ("Safe harbour", None), ("Colophon", "7")]
    _, targets, warnings = convert(tmp_path, rows, pages, [[1, "Colophon", 8], [1, "Colophon", 9]])
    # The wrapped heading has no second unambiguous witness for its offset.
    assert targets == [2, None, None, None, None, None, None]
    assert warnings == [[1]]


def test_explicit_destination_survives_a_disagreeing_heading_and_an_excluded_page(tmp_path):
    _, targets, warnings = convert(tmp_path, bookmarks=[[1, "Before sailing", 5]], end_page=3)
    assert targets == [5, None, None]
    assert warnings == [[1]]


@pytest.mark.parametrize("missing_top", [False, True])
def test_missing_heading_geometry_or_conflicting_outline_vetoes_a_match(missing_top):
    row = {"type": "toc-entry", "source_page": 1, "text": "Foreword", "page_label": "iii"}
    heading = {"type": "heading", "source_page": 2, "text": "Foreword"}
    pages = [{"number": 1, "ocr": False}, {"number": 2, "height": 700, "ocr": False,
             "lines": [{"size": 9, "text": "iii", "bbox": (245, 660, 255, 670)}]}]
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page()
        if not missing_top:
            heading["_top"] = 100
            doc.set_toc([[1, "Foreword", 1]])
        assert match_printed_contents([{"blocks": [row, heading]}], pages, 12, doc) == [1]
    assert "target_page" not in row


def test_direct_roman_folio_can_confirm_a_second_roman_heading(tmp_path):
    rows = [("Before sailing", "iv"), ("Across the\nnorthern waters", "v"), ("Safe harbour", "3")]
    pages = [("Before sailing", "IV"), *PAGES[1:]]
    _, targets, warnings = convert(tmp_path, rows, pages)
    assert targets == [2, 3, None]
    assert warnings == [[1]]


def test_conflicting_visible_page_number_invalidates_a_plausible_pair(tmp_path):
    pages = [*PAGES[:2], ("", "3"), PAGES[3]]
    _, targets, warnings = convert(tmp_path, pages=pages)
    assert targets == [2, None, None]
    assert warnings == [[1]]


def test_two_competing_offsets_cannot_confirm_each_other(tmp_path):
    rows = ROWS + [("The return", "5"), ("Afterword", "6")]
    pages = PAGES + [("The return", None), ("Afterword", None)]
    _, targets, warnings = convert(tmp_path, rows, pages)
    assert targets == [2, None, None, None, None]
    assert warnings == [[1]]


def test_only_the_unresolved_continuation_needs_review(tmp_path):
    rows = ROWS + [("The return", "4"), ("Lab notes", "5"), ("Missing appendix", "6")]
    pages = PAGES + [("The return", None), ("Lab notes", None)]
    _, targets, warnings = convert(tmp_path, rows, pages, per_sheet=3)
    assert targets == [3, 4, 6, 7, 8, None]
    assert warnings == [[2]]


@pytest.mark.parametrize("rows", [
    [ROWS[0], ROWS[2], ROWS[1]],  # Reversed order.
    [ROWS[0], ROWS[1], ("Safe harbour", "iii")],  # Different numbering systems.
    [ROWS[0], ROWS[1], ("Safe harbour", "2")],  # Inconsistent offsets.
    [ROWS[0], ROWS[1], ("Safe harbour", "3-4")],  # A range is not a single folio.
    [ROWS[0], ROWS[1], ("Safe harbour crossing", "3")],  # No prefix matching.
])
def test_isolated_match_cannot_justify_an_offset(tmp_path, rows):
    _, targets, warnings = convert(tmp_path, rows)
    assert targets == [2, None, None]
    assert warnings == [[1]]
