"""Regression coverage for damaged invisible search layers on raster books."""
from __future__ import annotations

import pymupdf as fitz
import pytest
from PIL import Image

from backend import extract, scan_text
from backend.models import BookUpdate, Settings


CLEAN = ("On the way to the river we followed the old road. "
         "The birds in the forest sang a song for the children. "
         "This is where the story of the little village begins. "
         "We crossed the bridge and sat in the garden.")
BROKEN = CLEAN.replace("river", "ri|ver").replace("forest", "fo!est").replace("little", "lit~le")


def sheet(doc, text, *, visible=False, background=True):
    page = doc.new_page(width=420, height=600)
    if background:
        with fitz.open() as source:
            raster = source.new_page(width=420, height=600)
            if text:
                raster.insert_textbox((25, 60, 385, 450), CLEAN, fontsize=11)
            page.insert_image(page.rect, pixmap=raster.get_pixmap(dpi=100))
    if text:
        page.insert_textbox((25, 60, 385, 450), text, fontsize=11, render_mode=0 if visible else 3)
    return page


def line(text, y=40, x=20, end=320, size=10):
    return {"text": text, "bbox": (x, y, end, y + 10), "size": size,
            "runs": [{"text": text}], "block": y, "line": 0, "_ocr": True, "dir": (1, 0)}


@pytest.mark.parametrize("options", [
    {"ocr": "off"}, {"ocr": "always"}, {"mode": "facsimile"},
    {"ocr_language": "msa"}, {"ocr_language": "ind"}, {"ocr_language": "jawi"},
    {"ocr_language": "ara"}, {"ocr_language": "eng+msa"},
])
def test_recovery_respects_explicit_settings(options):
    with fitz.open() as doc:
        for _ in range(3):
            sheet(doc, BROKEN)
        assert not scan_text.scan_language(doc, [0, 1, 2], options, "eng+msa+ind+ara+jawi")


@pytest.mark.parametrize("text,options", [
    (CLEAN, {}), (BROKEN, {"visible": True}), (BROKEN, {"background": False}),
    ("se|lamat pa!gi sem~ua " * 20, {}),
])
def test_clean_visible_or_unrelated_layers_are_left_alone(text, options):
    with fitz.open() as doc:
        for _ in range(3):
            sheet(doc, text, **options)
        assert not scan_text.scan_language(doc, [0, 1, 2], {}, "eng")


def test_bounded_probe_needs_repeated_damage_and_installed_language():
    with fitz.open() as doc:
        for text in (BROKEN, CLEAN, CLEAN, BROKEN):
            sheet(doc, text)
        assert not scan_text.scan_language(doc, [0, 1, 2], {}, "eng")
        assert not scan_text.scan_language(doc, [0, 1, 2, 3], {}, None)
        assert scan_text.scan_language(doc, [0, 1, 2, 3], {}, "eng+msa") == "eng"
        assert not scan_text.eligible(doc[0], "هذا نص واضح باللغة العربية")
        assert not scan_text.eligible(doc[0], "12345")


def test_blank_preview_needs_full_resolution_confirmation(tmp_path):
    preview = tmp_path / "blank.png"
    Image.new("L", (8, 8), 255).save(preview)
    with fitz.open() as doc:
        blank = sheet(doc, "")
        assert scan_text.white_sheet(blank, preview)
        marked = sheet(doc, CLEAN)
        assert not scan_text.white_sheet(marked, preview)
        assert not scan_text.white_sheet(sheet(doc, "", background=False), preview)


@pytest.mark.parametrize("candidate", ["", CLEAN[:35], BROKEN, "Different subject and title. " * 10])
def test_rejects_empty_short_damaged_or_unrelated_recognition(candidate, monkeypatch):
    monkeypatch.setattr(scan_text, "read_layer", lambda *a: [line(candidate)])
    assert not scan_text.replacement(None, BROKEN, "eng", 0, None)


def test_ambiguous_stroke_requires_supporting_text(monkeypatch):
    monkeypatch.setattr(scan_text, "read_layer", lambda *a: [line(CLEAN + " | agree. | disagree.")])
    recovered, = scan_text.replacement(None, BROKEN + " I agree.", "eng", 0, None)
    assert recovered["text"].endswith("I agree. | disagree.")
    assert recovered["runs"] == [{"text": recovered["text"]}]


def test_automatic_recovery_preserves_pictures_on_uncertain_retry_and_skips_empty_sheet(tmp_path, monkeypatch):
    source = tmp_path / "input.pdf"
    with fitz.open() as doc:
        for text in (BROKEN, BROKEN, BROKEN, ""):
            sheet(doc, text)
        sheet(doc, CLEAN, visible=True)
        doc.save(source)
    calls = []

    def recognized(page, language, *_):
        calls.append((page.number, language))
        if page.number == 1:
            return []
        if page.number == 2:
            raise RuntimeError("No OCR available")
        return [line(text.strip() + ".", 50 + 15 * i) for i, text in enumerate(CLEAN.split(".")[:-1])]

    monkeypatch.setattr(extract, "resolve_ocr_language", lambda _: "eng+msa")
    monkeypatch.setattr(scan_text, "read_layer", recognized)
    settings = Settings().model_dump()
    result = extract.extract_document(str(source), str(tmp_path / "assets"), settings, known_metadata={"title": "River"})
    BookUpdate(chapters=result["chapters"])
    assert calls == [(0, "eng"), (1, "eng"), (2, "eng")]
    assert result["stats"]["ocr_pages"] == 1
    messages = {w["code"]: w["pages"] for w in result["warnings"]}
    assert messages["scan_layer_replaced"] == messages["ocr_review"] == [1]
    assert messages["scan_layout"] == [2]
    assert messages["ocr_failed"] == [3]
    assert messages["blank_pages_omitted"] == [4]
    blocks = [b for c in result["chapters"] for b in c["blocks"]]
    assert [b["source_page"] for b in blocks if b["type"] == "image"] == [2, 3]
    assert (tmp_path / "assets/source-4.jpg").is_file()
    assert "river" in blocks[0]["text"]
    assert any(b["source_page"] == 5 and "river" in b.get("text", "") for b in blocks)


def test_uneven_scan_sizes_and_overlapping_fragments_keep_reading_order():
    rows = [line("the river", 40, 263, 330, 12), line("The old road leads into the woods by", 41, 20, 277, 12),
            line("and the river runs past the little houses.", 60, size=12),
            line("Another family lives across the meadow", 79, x=39, size=12),
            line("in a house with two small windows.", 98, size=12),
            line("A Winter Morning", 140, end=150, size=12),
            line("The children return before the sun rises.", 167, size=12)]
    ordered = scan_text.prose_rows(rows, 9.5)
    blocks = extract._paragraphs(ordered, 1, 9.5, {})
    assert [b["type"] for b in blocks] == ["paragraph", "paragraph", "heading", "paragraph"]
    assert "by the river and the river" in blocks[0]["text"]
    assert "meadow in a house" in blocks[1]["text"]
    assert blocks[2]["level"] == 2


def test_discard_only_detached_mis_sized_lowercase_mark():
    end = line("This is the end.", 80, end=140)
    mark = line("a", 80, x=250, end=260, size=20)
    assert len(scan_text.prose_rows([end, mark], 10)) == 1
    assert len(scan_text.prose_rows([end, dict(mark, size=10)], 10)) == 2
    assert len(scan_text.prose_rows([end, dict(mark, text="A")], 10)) == 2


def test_dialogue_and_short_final_bibliography():
    rows = [line("A: What will we see when we reach", 50), line("the little village by the river?", 65, x=35),
            line("B: I will show you the orchards.", 82), line("A: Do the trees have flowers now?", 99)]
    blocks = extract._paragraphs(scan_text.prose_rows(rows, 10), 1, 10, {})
    assert len(blocks) == 3 and "reach the little" in blocks[0]["text"]
    rows = [line("RIVERS", 50, end=64, size=11),
            line("River, A. A Walk by the Thames. London University", 78),
            line("Press, 1984.", 92, x=56, end=108), line("Wood, B. The Crossing. London, 1993.", 106)]
    blocks = extract._paragraphs(scan_text.prose_rows(rows, 10), 1, 10, {})
    assert len(blocks) == 3 and blocks[0]["type"] == "heading"
    assert "University Press, 1984." in blocks[1]["text"]


def test_single_star_with_small_detached_note_uses_numeric_link_and_preserves_symbol():
    rows = [line("A long row of printed prose about the valley.", 300 + i * 14) for i in range(10)]
    rows += [line("See also the new map.*", 440), line("* Map held by the village archive.", 490, size=8)]
    assert not scan_text.split_star_note(rows[:-1], 550)[1]
    assert not scan_text.split_star_note(rows + [line("* Another note.", 500, size=8)], 550)[1]
    assert not scan_text.split_star_note(rows[:-1] + [dict(rows[-1], size=10)], 550)[1]
    body, notes = scan_text.split_star_note(scan_text.prose_rows(rows, 10), 550)
    blocks = extract._paragraphs(body, 8, 10, {})
    note, = extract._chapter_notes(notes, blocks, 8, {})
    assert note["id"] == "note-8-0" and note["text"] == rows[-1]["text"]
    assert blocks[-1]["runs"][-1] == {"text": "*", "superscript": True, "note_id": note["id"]}


def test_ambiguous_glyphs_and_run_together_words_need_adjacent_evidence():
    rows = [line("On the hil] the natura] light reveals the roof ofLake House."),
            line("We wil] 1ake the road. IfIgo early, | can catch the train.")]
    old = ("On the hill the natural light reveals the roof of Lake House. "
           "We will take the road. If I go early, I can catch the train.")
    recovered = scan_text.corroborate(rows, old)
    assert " ".join(row["text"] for row in recovered) == old
    assert "hil]" in rows[0]["text"]


def test_keep_legitimate_brackets_names_and_conflicting_evidence():
    text = "A [small hill] stands here. The label] fades. MacArthur left. A ca] ran."
    old = "A small hill stands here. A label elsewhere. Mac Arthur returned. A cat ran. A cal ran."
    assert scan_text.corroborate([line(text)], old)[0]["text"] == text


def test_detached_vertical_stroke_can_use_the_next_printed_row_for_context():
    rows = [line("On that day,"), line("|"), line("heard the good news.")]
    assert scan_text.corroborate(rows, "On that day, I heard the good news.")[1]["text"] == "I"
    assert scan_text.corroborate(rows, "The new road I saw.")[1]["text"] == "|"


def test_abbreviations_websites_and_ornaments_do_not_trigger_book_wide_ocr():
    with fitz.open() as doc:
        for _ in range(3):
            sheet(doc, CLEAN + " At 5 p.m. ... visit example.org or sample.test. ---")
        assert not scan_text.scan_language(doc, [0, 1, 2], {}, "eng")


def test_star_note_and_recovered_words_survive_both_exports(tmp_path):
    from uuid import uuid4
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile
    from backend.epub import build_epub, build_kepub, validate_structure
    from backend.storage import tool_path

    rows = [line("Our walk takes us along the wooded trail.", 140 + i * 14) for i in range(5)]
    rows += [line("We climb the hil] as the sun sets.*", 210), line("* The river is a mile away.", 490, size=8)]
    rows = scan_text.corroborate(rows, "We climb the hill as the sun sets.")
    for row in rows:
        row["runs"] = [{"text": row["text"]}]
    body, notes = scan_text.split_star_note(scan_text.prose_rows(rows, 10), 550)
    blocks = extract._paragraphs(body, 1, 10, {})
    for index, block in enumerate(blocks):
        block["id"] = f"block-{index}"
    blocks += extract._chapter_notes(notes, blocks, 1, {})
    # Export only public fields, as at the end of extract_document.
    blocks = [{k: v for k, v in block.items() if not k.startswith("_")} for block in blocks]
    chapters = [{"id": "chapter-1", "title": "Sunset", "source_page": 1, "blocks": blocks}]
    validated = BookUpdate(chapters=chapters)
    book = {"id": uuid4().hex, "metadata": {"title": "Sunset", "language": "en", "author": ""},
            "settings": Settings(cover_page=None).model_dump(),
            "chapters": [c.model_dump(exclude_none=True) for c in validated.chapters]}
    epub = build_epub(book, tmp_path, tmp_path / "book.epub")
    paths = [epub]
    if tool_path("kepubify"):
        paths.append(build_kepub(epub, tmp_path / "book.kepub.epub"))
    for path in paths:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            xml = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            assert "climb the hill" in "".join(xml.itertext())
            assert "".join(xml.find('.//{*}a[@href="#note-1-0"]').itertext()) == "*"
            assert xml.find('.//{*}a[@href="#ref-note-1-0"]') is not None
            assert "river is a mile" in "".join(xml.find('.//{*}aside').itertext())
