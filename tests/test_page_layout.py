"""Check geometry shared by multiple print pages without a book-specific template."""
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend import page_layout
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import BookUpdate, Settings
from backend.storage import tool_path


def convert(doc, tmp_path, **options):
    settings = Settings(cover_page=None, **options).model_dump()
    source = tmp_path / "input.pdf"
    tmp_path.mkdir(parents=True, exist_ok=True)
    doc.save(source)
    result = extract_document(str(source), str(tmp_path / "assets"), settings,
                              known_metadata={"title": "Night Walk"})
    BookUpdate(chapters=result["chapters"])
    return dict(result, id=uuid4().hex, settings=settings)


def nested(linked=True, mismatch=False):
    doc = fitz.open()
    for _ in range(4):
        doc.new_page(width=400, height=600)
    doc.set_toc([[1, "Contents", 1], [1, "Part One", 2],
                 [2, "1 | The Orchard", 3], [2, "2 | The Bridge", 4]])
    doc[0].insert_text((50, 70), "Contents", fontsize=23)
    doc[1].insert_text((50, 80), "Part One", fontsize=23)
    for n, title in enumerate(("The Orchard", "The Bridge"), 2):
        top = n * 40 + 55
        doc[0].insert_text((50, top), title)
        if linked:
            doc[0].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(45, top - 14, 175, top + 3),
                                "page": n, "to": fitz.Point(0, 0)})
        page = doc[n]
        with fitz.open() as drawing:
            number = drawing.new_page(width=80, height=80)
            number.insert_text((30, 55), str(n - 1), fontsize=32)
            page.insert_image(fitz.Rect(160, 42, 240, 122), pixmap=number.get_pixmap())
        page.insert_text((130, 165), "Unrelated" if mismatch and n == 2 else title, fontsize=22)
        page.insert_textbox(fitz.Rect(40, 185, 360, 550), "The narrow path led through the woods. " * 14, fontsize=12)
    return doc


def test_nested_bookmarks_use_link_and_heading_evidence_in_both_formats(tmp_path):
    book = convert(nested(), tmp_path)
    assert [c["source_page"] for c in book["chapters"]] == [1, 2, 3, 4]
    for chapter in book["chapters"][-2:]:
        assert chapter["blocks"][0]["image_role"] == "chapter-mark"
        assert chapter["blocks"][1]["type"] == "heading"
    files = [build_epub(book, tmp_path, tmp_path / "book.epub")]
    if tool_path("kepubify"):
        files.append(build_kepub(files[0], tmp_path / "book.kepub.epub"))
    for path in files:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            root = ET.fromstring(archive.read("EPUB/chapter-3.xhtml"))
            assert len(root.findall(".//{*}h1")) == 1
            assert root.find('.//{*}figure[@class="chapter-mark"]//{*}img') is not None


@pytest.mark.parametrize("linked,mismatch,enabled,starts", [
    (False, False, True, [1, 2]), (True, True, True, [1, 2, 4]), (True, False, False, [1]),
])
def test_unconfirmed_nested_chapters_are_not_promoted(tmp_path, linked, mismatch, enabled, starts):
    book = convert(nested(linked, mismatch), tmp_path, detect_chapters=enabled)
    assert [c["source_page"] for c in book["chapters"]] == starts


def test_clip_of_continued_frame_is_omitted_only_with_cleanup(tmp_path):
    doc = fitz.open()
    doc.new_page(width=400, height=600).insert_text((40, 80), "The first page of the story.")
    page = doc.new_page(width=400, height=600)
    for coords in [(60, -452, 340, -451), (60, 48, 340, 49), (60, -452, 61, 49), (339, -452, 340, 49)]:
        page.draw_rect(coords, color=None, fill=(.6, .6, .6))
    assert page_layout.empty_frame(page, page.get_drawings())
    assert convert(doc, tmp_path / "clean")["stats"]["blank_pages"] == 1
    assert convert(doc, tmp_path / "keep", remove_headers=False, ocr="off")["stats"]["blank_pages"] == 0
    page.draw_circle((120, 120), 6)
    assert not page_layout.empty_frame(page, page.get_drawings())


def test_drawn_list_items_keep_their_own_lines_and_heading_across_pages(tmp_path):
    doc = fitz.open()
    for n in range(4):
        p = doc.new_page(width=400, height=600)
        if n != 3:
            top = 525 if n == 2 else 360
            p.insert_text((200 - fitz.get_text_length("CHECKLIST", fontsize=10) / 2, top), "CHECKLIST", fontsize=10)
        if n == 2:
            continue
        top = 60 if n == 3 else 390
        for i, text in enumerate(("Look along the path.", "Visit the old house.")):
            p.draw_circle((56, top + 16 * i - 4), 1.8, color=(0, 0, 0), fill=(0, 0, 0))
            p.insert_text((67, top + 16 * i), text, fontsize=12)
    book = convert(doc, tmp_path)
    blocks = [b for c in book["chapters"] for b in c["blocks"]]
    assert len([b for b in blocks if b["type"] == "list-item"]) == 6
    assert sum(b["type"] == "heading" and b["text"] == "CHECKLIST" for b in blocks) == 3


def test_wrapped_list_item_continues_over_a_page_boundary(tmp_path):
    doc = fitz.open()
    p = doc.new_page(width=400, height=600)
    for i, text in enumerate(("Cross the bridge.", "Follow the river")):
        p.draw_circle((56, 478 + 16 * i), 1.8, color=(0, 0, 0), fill=(0, 0, 0))
        p.insert_text((67, 482 + 16 * i), text, fontsize=12)
    p = doc.new_page(width=400, height=600)
    p.insert_text((67, 60), "to the sea.", fontsize=12)
    p.insert_text((35, 116), "Here begins a separate paragraph.", fontsize=12)
    result = convert(doc, tmp_path)
    blocks = result["chapters"][0]["blocks"]
    assert [b["type"] for b in blocks] == ["list-item", "list-item", "paragraph"]
    assert blocks[1]["text"] == "Follow the river to the sea."
    assert blocks[1]["source_end_page"] == 2
