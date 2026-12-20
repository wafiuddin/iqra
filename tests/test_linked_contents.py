"""Printed navigation with split PDF links, nested bookmarks and underlines."""
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend.contents import extract_contents
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import _lines, extract_document
from backend.models import BookUpdate, Settings
from backend.storage import tool_path


OUTLINE = [
    [1, "Contents", 1], [1, "About the expedition", 4],
    [1, "Part A | Springs", 5], [2, "The mountain path", 6], [2, "Mapping the watershed", 7],
    [1, "Part B | Currents", 8], [2, "Arriving at the port", 9], [2, "The last crossing", 10],
    [1, "Acknowledgments", 11],
]


def linked_row(page, y, text, target, *, centered=False):
    length = fitz.get_text_length(text, fontsize=13)
    left = (page.rect.width - length) / 2 if centered else 54
    page.insert_text((left, y), text, fontsize=13)
    # Underlines broken at styling boundaries can resemble dozens of table rules.
    for i in range(4):
        x = left + length * i / 4
        page.draw_line((x, y + 1), (x + length / 4, y + 1), width=.7)
    box = fitz.Rect(left, y - 15, left + length, y + 4)
    page.insert_link({"kind": fitz.LINK_GOTO, "from": box, "page": target - 1})
    return box


def fixture(tmp_path, *, extra=None, bookmark=True):
    path = tmp_path / "linked.pdf"
    with fitz.open() as doc:
        for _ in range(11):
            doc.new_page(width=450, height=600)
        page = doc[0]
        text = "Contents"
        page.insert_text(((450 - fitz.get_text_length(text, fontsize=20)) / 2, 75), text, fontsize=20)
        page.draw_rect((120, 87, 330, 88), color=None, fill=(0, 0, 0))
        linked_row(page, 130, "Contents", 1)
        linked_row(page, 160, "About the expedition", 4)
        linked_row(page, 200, "Part A", 5, centered=True)
        linked_row(page, 225, "Springs", 5, centered=True)
        area = linked_row(page, 265, "The mountain path", 6)
        linked_row(page, 300, "Mapping the watershed", 7)
        if extra == "conflict":
            page.insert_link({"kind": fitz.LINK_GOTO, "from": area, "page": 9})
        elif extra == "vertical":
            page.draw_line((54, 129), (54, 355))
        elif extra == "stray":
            page.draw_line((54, 320), (168, 320), width=.8)
        elif extra == "thick":
            page.draw_line((54, 161), (180, 161), width=5)
        elif extra == "shape":
            page.draw_circle((280, 350), 20)
        second = doc[1]
        linked_row(second, 90, "Part B", 8, centered=True)
        linked_row(second, 115, "Currents", 8, centered=True)
        linked_row(second, 160, "Arriving at the port", 9)
        linked_row(second, 190, "The last crossing", 10)
        final = doc[2]
        linked_row(final, 90, "A different sentence." if extra == "prose" else "Acknowledgments", 11)
        for _, title, number in OUTLINE[1:]:
            doc[number - 1].insert_text((54, 110), title, fontsize=18)
            doc[number - 1].insert_text((54, 160), "The expedition set off from the valley before sunrise.")
        if bookmark:
            doc.set_toc(OUTLINE)
        doc.save(path)
    return path


def convert(tmp_path, **kwargs):
    path = fixture(tmp_path, **kwargs)
    settings = Settings(cover_page=None, ocr="off").model_dump()
    result = extract_document(str(path), str(tmp_path / "assets"), settings, known_metadata={"title": "Rivers"})
    BookUpdate(chapters=result["chapters"])
    return dict(result, id=uuid4().hex, settings=settings)


def test_underlined_contents_follow_the_printed_sequence_and_matching_outline(tmp_path):
    book = convert(tmp_path)
    rows = [r for c in book["chapters"] for r in c["blocks"] if r["type"] == "toc-entry"]
    assert [[r["level"], r["text"], r["target_page"]] for r in rows] == OUTLINE
    assert [r["source_page"] for r in rows] == [1] * 5 + [2] * 3 + [3]
    assert book["stats"]["preserved_pages"] == 0
    files = [build_epub(book, tmp_path, tmp_path / "book.epub")]
    if tool_path("kepubify"):
        files.append(build_kepub(files[0], tmp_path / "book.kepub.epub"))
    for path in files:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            first = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            links = first.findall('.//{*}a[@class="toc-row"]')
            assert ["".join(link.itertext()) for link in links] == [r["text"] for r in rows]
            assert [link.get("href").split("#")[-1] for link in links] == [f"page-{r['target_page']}" for r in rows]


@pytest.mark.parametrize("extra", ["vertical", "stray", "thick", "shape", "conflict"])
def test_unexplained_drawing_or_disagreeing_links_keep_the_original_page(tmp_path, extra):
    book = convert(tmp_path, extra=extra)
    first = [r for c in book["chapters"] for r in c["blocks"] if r["source_page"] == 1]
    assert [r["type"] for r in first] == ["image"]
    assert any(w["code"] == "contents_review" for w in book["warnings"])


def test_shared_link_target_alone_cannot_join_separate_rows(tmp_path):
    with fitz.open(fixture(tmp_path, bookmark=False)) as doc:
        page = doc[0]
        result = extract_contents(doc, page, _lines(page.get_text("dict")))
        assert [b["text"] for b in result["blocks"] if b.get("target_page") == 5] == ["Part A", "Springs"]


def test_short_continuation_requires_a_confirming_outline(tmp_path):
    with fitz.open(fixture(tmp_path, extra="prose")) as doc:
        page = doc[2]
        assert extract_contents(doc, page, _lines(page.get_text("dict")), continuing=True) is None
