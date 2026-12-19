"""Printed-page regressions use synthetic text and images only."""
import uuid
import zipfile

import pymupdf as fitz
import pytest

from backend.epub import build_epub, validate_structure
from backend.extract import _chapter_notes, _join_runs, _margin_key, _paragraphs, _text, extract_document
from backend.models import BookUpdate, Settings
from backend.print_layout import masked_blank, note_continuation, photo_captions, split_notes, visible_link


def line(text, y, *, size=12, runs=None, left=40, block=0, direction=(1, 0)):
    return {"text": text, "size": size, "runs": runs or [{"text": text}],
            "bbox": (left, y, left + 135, y + size), "block": block, "dir": direction}


def test_changing_folios_do_not_hide_repeated_running_headers():
    assert _margin_key("xxi \uf8ef ISLAND JOURNAL") == _margin_key("22 | Island Journal")
    assert _margin_key("Island Journal  |  xv") == _margin_key("Island Journal \uf8ef 105")
    assert _margin_key("1901 First voyage") != _margin_key("1902 First voyage")


def test_covered_header_requires_a_visibly_blank_sheet():
    with fitz.open() as pdf:
        page = pdf.new_page(width=400, height=600)
        page.insert_text((40, 40), "Printer header")
        page.draw_rect((20, 10, 280, 55), color=None, fill=(1, 1, 1))
        lines = [line("Printer header", 30)]
        assert masked_blank(page, lines, page.get_drawings())
        page.insert_text((50, 200), "Ink that must not be discarded.")
        assert not masked_blank(page, lines, page.get_drawings())


def test_review_links_only_on_visible_content():
    with fitz.open() as pdf:
        page = pdf.new_page(width=400, height=600)
        page.insert_text((40, 160), "A visible link")
        page.insert_link({"kind": fitz.LINK_URI, "uri": "https://example.test", "from": fitz.Rect(40, 50, 130, 62)})
        page = pdf.reload_page(page)
        assert not visible_link(page)
        page.insert_link({"kind": fitz.LINK_URI, "uri": "https://example.test", "from": fitz.Rect(40, 145, 130, 165)})
        page = pdf.reload_page(page)
        assert visible_link(page)


@pytest.mark.parametrize("angle", [0, 90])
def test_photo_becomes_one_figure_with_an_editable_caption(tmp_path, angle):
    with fitz.open() as pdf:
        page = pdf.new_page(width=400, height=600)
        image = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 240, 320), False)
        image.clear_with(87)
        page.insert_image((40, 80, 280, 400), stream=image.tobytes("png"))
        page.insert_text((298, 400) if angle else (40, 418), "Plate 2 A seaside village", fontsize=10, rotate=angle)
        pdf.save(tmp_path / "source.pdf")
    settings = Settings(cover_page=None).model_dump()
    result = extract_document(str(tmp_path / "source.pdf"), str(tmp_path / "assets"), settings)
    assert result["stats"]["preserved_pages"] == 0
    [block] = result["chapters"][0]["blocks"]
    assert block["type"] == "image" and block["text"] == "Plate 2 A seaside village"
    pixmap = fitz.Pixmap(str(tmp_path / "assets" / block["src"]))
    assert (pixmap.width > pixmap.height) == bool(angle)
    path = build_epub(dict(result, settings=settings, id=uuid.uuid4().hex), tmp_path, tmp_path / "sample.epub")
    with zipfile.ZipFile(path) as archive:
        assert b"<figcaption>Plate 2 A seaside village</figcaption>" in archive.read("EPUB/chapter-1.xhtml")


def test_caption_does_not_swallow_nearby_prose():
    image = {"bbox": (40, 80, 280, 400)}
    caption = line("Plate 4 The harbour", 405, block=1)
    assert not photo_captions([image], [caption, line("A new section begins.", 448, block=2)], 400, 600)


def note_lines():
    body = line("The lighthouse1 remained.", 240, runs=[
        {"text": "The lighthouse"}, {"text": "1", "superscript": True}, {"text": " remained."}])
    note = line("1 Built in 1892.", 480, size=9, runs=[{"text": "1"}, {"text": " Built in 1892."}], block=2)
    return body, note


def test_references_require_unambiguous_note_evidence():
    body, note = note_lines()
    for lines in ([body, body, note], [body, {**note, "size": 12}], [line("Unrelated text", 240), note]):
        assert split_notes(lines, 12, 600) == (lines, [])


def test_linked_note_roundtrip_and_edits_do_not_create_dangling_links(tmp_path):
    body, notes = split_notes(list(note_lines()), 12, 600)
    blocks = _paragraphs(body, 2, 12, {})
    blocks[0]["id"] = "paragraph"
    blocks.extend(_chapter_notes(notes, blocks, 2, {}))
    blocks = [{k: v for k, v in block.items() if not k.startswith("_")} for block in blocks]
    update = BookUpdate(chapters=[dict(id="chapter", title="A walk", source_page=2, blocks=blocks)])
    book = dict(id=uuid.uuid4().hex, metadata=dict(title="A walk", author="J. River"),
                metadata_detection={"author": {"role": "compiler", "value": "J. River"}},
                settings=Settings().model_dump(), chapters=update.model_dump(exclude_none=True)["chapters"])

    def export():
        path = build_epub(book, tmp_path, tmp_path / "book.epub")
        assert not validate_structure(path)
        with zipfile.ZipFile(path) as archive:
            assert b'property="role" scheme="marc:relators">com</meta>' in archive.read("EPUB/package.opf")
            return archive.read("EPUB/chapter-1.xhtml").decode()

    xml = export()
    assert 'epub:type="noteref"' in xml and 'href="#note-2-1"' in xml
    assert 'epub:type="footnote"' in xml and 'href="#ref-note-2-1"' in xml
    saved = book["chapters"][0]["blocks"]
    saved[0]["text"] = "An edited paragraph."
    assert 'href="#ref-' not in export()
    saved[0]["text"] = blocks[0]["text"]
    saved.pop()
    assert 'epub:type="noteref"' not in export()


def test_continued_note_requires_rule_and_consecutive_notes():
    body = [line("The next afternoon", 370), line("Second paragraph of the earlier note.", 446, size=9)]
    notes = [("2", [line("2 Another source.", 460, size=9)])]
    previous = {"id": "note-1-1"}
    with fitz.open() as pdf:
        pdf.new_page(width=400, height=600)
        page = pdf.new_page(width=400, height=600)
        assert not note_continuation(page, body, notes, previous)
        page.draw_line((40, 440), (140, 440))
        assert note_continuation(page, body, notes, previous) == body[1:]
        assert not note_continuation(page, body, notes, {"id": "note-1-3"})


def test_bibliography_wraps_preserve_the_domain_and_bullet():
    runs = _join_runs([{"text": "Details at https://example."}], [{"text": "net/paper."}], True)
    assert _text(runs) == "Details at https://example.net/paper."
    assert _text(_join_runs([{"text": "1901–"}], [{"text": "1972"}], True)) == "1901–1972"
    blocks = _paragraphs([line("• Archive,", 300), line("Riverside", 316, left=58)], 1, 12, {})
    assert [(b["type"], b["text"]) for b in blocks] == [("list-item", "Archive, Riverside")]
