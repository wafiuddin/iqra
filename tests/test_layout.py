"""End-to-end checks against real PDF glyphs, geometry, and rendered fallbacks."""
from collections import Counter
from pathlib import Path
import re
import unicodedata

import pymupdf
import pytest
from PIL import Image

from backend.extract import extract_document
from backend.models import Chapter


def convert(source, tmp_path, **settings):
    return extract_document(str(source), str(tmp_path / "assets"), {"cover_page": None, **settings})


def blocks(result):
    return [block for chapter in result["chapters"] for block in chapter["blocks"]]


def text(result):
    return "\n".join(block["text"] for block in blocks(result))


def save(doc, path):
    doc.save(path)
    doc.close()


def unicode_page(doc):
    page = doc.new_page()
    page.insert_font(fontname="testunicode", fontbuffer=pymupdf.Font("cjk").buffer)
    return page


def test_two_columns_follow_left_column_then_right_column(tmp_path):
    source = tmp_path / "columns.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((55, 72), "A JOURNEY THROUGH THE COASTAL REGIONS", fontsize=19)
    left = [f"Left marker {i} tells a story about the coast." for i in range(1, 6)]
    right = [f"Right marker {i} continues the coastal story." for i in range(1, 6)]
    # Intentionally interleave source objects: content-stream order is not reading order.
    for index, (first, second) in enumerate(zip(left, right)):
        page.insert_text((40, 130 + index * 24), first, fontsize=9)
        page.insert_text((320, 130 + index * 24), second, fontsize=9)
    save(doc, source)
    result = convert(source, tmp_path)
    content = text(result)
    positions = [content.index(phrase) for phrase in left + right]
    assert positions == sorted(positions)
    assert result["stats"]["preserved_pages"] == 0
    assert any(w["code"] == "columns" for w in result["warnings"])


def test_reflow_preserves_actual_source_glyph_tokens_except_running_margins(tmp_path):
    source = tmp_path / "tokens.pdf"
    doc = pymupdf.open()
    original_tokens = []
    for number in range(1, 5):
        page = doc.new_page()
        page.insert_text((55, 25), "RUNNING MARGIN", fontsize=8)
        page.insert_text((290, 815), str(number), fontsize=8)
        paragraph = (f"Voyage {number} began in the harbour. There were three boats, three lanterns, "
                     "and a weathered map. The captain kept every detail in a leather notebook.")
        page.insert_textbox(pymupdf.Rect(55, 120, 500, 350), paragraph, fontsize=12)
        actual_glyph_text = page.get_text("text", clip=pymupdf.Rect(0, 80, 595, 760))
        original_tokens.extend(re.findall(r"\w+|[^\w\s]", actual_glyph_text))
    save(doc, source)
    result = convert(source, tmp_path, mode="reflow")
    converted_tokens = re.findall(r"\w+|[^\w\s]", text(result))
    assert Counter(converted_tokens) == Counter(original_tokens)
    assert "RUNNING MARGIN" not in text(result)


def test_continuing_paragraph_crosses_page_boundary_without_split(tmp_path):
    source = tmp_path / "continuation.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((55, 755), "They followed the winding path toward", fontsize=12)
    doc.new_page().insert_text((55, 100), "the lighthouse at the edge of the bay.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    paragraphs = [block for block in blocks(result) if block["type"] == "paragraph"]
    assert len(paragraphs) == 1
    assert paragraphs[0]["text"] == "They followed the winding path toward the lighthouse at the edge of the bay."
    assert paragraphs[0]["source_page"] == 1
    assert (tmp_path / "assets/source-2.jpg").is_file()


def test_continuation_stops_when_previous_page_ends_near_top(tmp_path):
    source = tmp_path / "separate-fragments.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((55, 755), "An account of", fontsize=12)
    doc.new_page().insert_text((55, 100), "the coast", fontsize=12)
    doc.new_page().insert_text((55, 100), "another unrelated fragment.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    paragraphs = [block["text"] for block in blocks(result) if block["type"] == "paragraph"]
    assert paragraphs == ["An account of the coast", "another unrelated fragment."]


@pytest.mark.parametrize("indent, joins", [(0, True), (18, False)])
def test_capitalized_cross_page_continuation_requires_unindented_body_edge(tmp_path, indent, joins):
    source = tmp_path / "proper-noun.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((55, 740), "The obvious choice was Malay.", fontsize=12)
    page.insert_text((55, 757), "It was imperative that if the", fontsize=12)
    page = doc.new_page()
    page.insert_text((55 + indent, 100), "Chinese joined the discussion, their concerns", fontsize=12)
    page.insert_text((55, 117), "would be heard by everyone at the meeting", fontsize=12)
    page.insert_text((55, 134), "and recorded carefully for the next discussion.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    paragraphs = [block for block in blocks(result) if block["type"] == "paragraph"]
    assert len(paragraphs) == (1 if joins else 2)
    assert ("if the Chinese" in paragraphs[0]["text"]) is joins


@pytest.mark.parametrize("enabled, expected", [(True, "extraordinary"), (False, "extra- ordinary")])
def test_line_end_hyphenation_cleanup_is_switchable(tmp_path, enabled, expected):
    source = tmp_path / "hyphen.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((55, 130), "An extra-\nordinary discovery awaits the reader.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path, dehyphenate=enabled)
    assert f"An {expected} discovery" in text(result)


def test_ligatures_expand_without_changing_accents(tmp_path):
    source = tmp_path / "ligatures.pdf"
    doc = pymupdf.open()
    page = unicode_page(doc)
    page.insert_text((55, 120), "An ofﬁce with ﬂowers and a café nearby.", fontsize=12, fontname="testunicode")
    assert "ﬁ" in page.get_text()
    save(doc, source)
    result = convert(source, tmp_path)
    assert "An office with flowers and a café nearby." in text(result)


def test_ruled_table_is_preserved_and_explained(tmp_path):
    source = tmp_path / "table.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((55, 100), "Harbour observations", fontsize=18)
    for x in (55, 220, 420):
        page.draw_line((x, 150), (x, 330))
    for y in (150, 210, 270, 330):
        page.draw_line((55, y), (420, y))
    for (x, y, value) in [(65, 180, "Day"), (230, 180, "Tide"), (65, 240, "Monday"), (230, 240, "High"), (65, 300, "Tuesday"), (230, 300, "Low")]:
        page.insert_text((x, y), value, fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    assert result["stats"]["preserved_pages"] == 1
    assert [block["type"] for block in blocks(result)] == ["image"]
    assert any("tabular" in warning["message"] or "table" in warning["message"] for warning in result["warnings"])
    with Image.open(tmp_path / "assets" / blocks(result)[0]["src"]) as image:
        assert max(image.size) <= 1801


def test_mathematical_notation_falls_back_but_explicit_reflow_warns(tmp_path):
    source = tmp_path / "math.pdf"
    doc = pymupdf.open()
    page = unicode_page(doc)
    page.insert_text((55, 120), "Notation: ∫ ∑ √ ∞ ≤ ≥", fontsize=18, fontname="testunicode")
    assert "∫" in page.get_text()
    save(doc, source)
    automatic = convert(source, tmp_path)
    assert automatic["stats"]["preserved_pages"] == 1
    assert any("mathematical" in warning["message"] for warning in automatic["warnings"])
    explicit = convert(source, tmp_path, mode="reflow")
    assert "∫" in text(explicit)
    assert any(warning["code"] == "complex_reflow" for warning in explicit["warnings"])


def test_rtl_glyphs_require_review_and_auto_preserves_the_page(tmp_path):
    source = tmp_path / "rtl.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_htmlbox(pymupdf.Rect(50, 100, 500, 300), '<p dir="rtl">مرحبا بالعالم. هذا نص تجريبي.</p>')
    assert any(unicodedata.bidirectional(c) in ("R", "AL") for c in page.get_text())
    doc.xref_set_key(doc.pdf_catalog(), "Lang", "(ar)")
    save(doc, source)
    result = convert(source, tmp_path)
    assert result["metadata"]["language"] == "ar"
    assert result["stats"]["preserved_pages"] == 1
    assert any(warning["code"] == "rtl_review" for warning in result["warnings"])


def test_selected_range_retains_absolute_source_pages_and_preview_dimensions(tmp_path):
    source = tmp_path / "range.pdf"
    doc = pymupdf.open()
    for number in range(1, 6):
        page = doc.new_page()
        page.insert_text((55, 120), f"Source page {number} has a distinct paragraph.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path, start_page=4, end_page=5)
    assert result["stats"]["pages"] == 2
    assert result["stats"]["total_pages"] == 5
    assert {block["source_page"] for block in blocks(result)} == {4, 5}
    assert not (tmp_path / "assets/source-1.jpg").exists()
    for number in (4, 5):
        with Image.open(tmp_path / "assets" / f"source-{number}.jpg") as image:
            assert max(image.size) <= 1001
    for chapter in result["chapters"]:
        Chapter.model_validate(chapter)


def test_chapter_detection_can_be_disabled(tmp_path):
    source = tmp_path / "chapters.pdf"
    doc = pymupdf.open()
    for number in (1, 2, 3):
        page = doc.new_page()
        page.insert_text((55, 100), f"Chapter {number}", fontsize=24)
        page.insert_text((55, 150), "A full paragraph of the story is written here.", fontsize=12)
    doc.set_toc([[1, f"Chapter {number}", number] for number in (1, 2, 3)])
    save(doc, source)
    result = convert(source, tmp_path, detect_chapters=False)
    assert len(result["chapters"]) == 1
    assert all(f"Chapter {number}" in text(result) for number in (1, 2, 3))


def test_large_chapter_titles_near_top_are_not_running_headers(tmp_path):
    source = tmp_path / "top-chapters.pdf"
    doc = pymupdf.open()
    for number in (1, 2, 3):
        page = doc.new_page()
        page.insert_text((55, 55), f"Chapter {number}", fontsize=24)
        page.insert_text((55, 150), "A paragraph of the story belongs underneath this chapter title.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    assert [chapter["title"] for chapter in result["chapters"]] == ["Chapter 1", "Chapter 2", "Chapter 3"]
    assert all(f"Chapter {number}" in text(result) for number in (1, 2, 3))


def test_chapter_local_headers_and_deep_footers_are_removed_without_repeated_prose_loss(tmp_path):
    source = tmp_path / "chapter-margins.pdf"
    doc = pymupdf.open()
    for number in range(12):
        page = doc.new_page()
        page.insert_text((55, 100), f"CHAPTER {number // 3 + 1}. THE JOURNEY", fontsize=10)
        page.insert_text((290, 750), str(number + 1), fontsize=10)
        page.insert_text((55, 130), "The repeated opening is part of the story and must remain.", fontsize=12)
        page.insert_text((55, 170), f"Unique paragraph number {number} belongs to this page.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    content = text(result)
    assert "THE JOURNEY" not in content
    assert content.count("The repeated opening is part of the story and must remain.") == 12
    assert all(f"Unique paragraph number {number}" in content for number in range(12))
    assert not any(re.fullmatch(r"\d+", block["text"]) for block in blocks(result))


def test_centered_verse_preserves_stanza_layout_and_explicit_reflow_warns(tmp_path):
    source = tmp_path / "verse.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    verse = ["Across the quiet silver sea", "A little boat went by,", "Its lantern caught the evening breeze", "Beneath a velvet sky."]
    for index, phrase in enumerate(verse):
        width = pymupdf.get_text_length(phrase, fontsize=12)
        page.insert_text((297 - width / 2, 130 + index * 18), phrase, fontsize=12)
    page.insert_text((55, 300), "Ordinary prose follows the stanza in this mixed page.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    assert result["stats"]["preserved_pages"] == 1
    assert blocks(result)[0]["type"] == "image"
    assert any(warning["code"] == "verse_review" for warning in result["warnings"])
    forced = convert(source, tmp_path, mode="reflow")
    assert all(phrase in text(forced) for phrase in verse)
    assert any(warning["code"] == "complex_reflow" for warning in forced["warnings"])


def test_short_dialogue_is_not_mistaken_for_centered_verse(tmp_path):
    source = tmp_path / "dialogue.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    dialogue = ["'Where are we going?' she asked.", "'To the harbour,' came the answer.",
                "'Will the boat be there? I hope we have enough time.'", "'Yes, the captain promised to wait.'",
                "'Then we should hurry,' she said.", "'There is no need to run. The tide is still low.'"]
    for index, phrase in enumerate(dialogue):
        page.insert_text((55, 130 + index * 22), phrase, fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    assert result["stats"]["preserved_pages"] == 0
    assert all(phrase in text(result) for phrase in dialogue)


def test_bullet_markers_are_semantic_and_ordered_numbers_remain_literal(tmp_path):
    source = tmp_path / "lists.pdf"
    doc = pymupdf.open()
    page = unicode_page(doc)
    for index, phrase in enumerate(("• Bring a notebook.", "• Keep a pencil nearby.", "3. Record the date first.", "7. Keep the original sequence.")):
        page.insert_text((55, 120 + index * 24), phrase, fontsize=12, fontname="testunicode")
    save(doc, source)
    result = convert(source, tmp_path)
    items = [block for block in blocks(result) if block["type"] == "list-item"]
    assert [block["text"] for block in items] == ["Bring a notebook.", "Keep a pencil nearby."]
    assert all("•" not in "".join(run["text"] for run in item.get("runs", [])) for item in items)
    numbered = [block for block in blocks(result) if block["text"].startswith(("3.", "7."))]
    assert [block["type"] for block in numbered] == ["paragraph", "paragraph"]
    assert [block["text"] for block in numbered] == ["3. Record the date first.", "7. Keep the original sequence."]


def test_fragments_on_same_baseline_form_one_readable_paragraph(tmp_path):
    source = tmp_path / "justified-fragments.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    first = "The traveller knocked upon the door."
    width = pymupdf.get_text_length(first, fontsize=12)
    page.insert_text((55, 120), first, fontsize=12)
    page.insert_text((55 + width + 11, 120), "It was", fontsize=12)
    page.insert_text((55, 136), "opened by the captain a moment later.", fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    paragraphs = [block["text"] for block in blocks(result) if block["type"] == "paragraph"]
    assert paragraphs == ["The traveller knocked upon the door. It was opened by the captain a moment later."]


def test_consecutive_indented_short_paragraphs_are_not_collapsed(tmp_path):
    source = tmp_path / "short-paragraphs.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, phrase in [(55, 120, "The story has a wrapped opening that reaches"),
                         (55, 136, "the left margin on its second line."),
                         (73, 152, "A new short paragraph stands alone."),
                         (73, 168, "Another short paragraph follows it.")]:
        page.insert_text((x, y), phrase, fontsize=12)
    save(doc, source)
    result = convert(source, tmp_path)
    paragraphs = [block["text"] for block in blocks(result) if block["type"] == "paragraph"]
    assert paragraphs == ["The story has a wrapped opening that reaches the left margin on its second line.",
                          "A new short paragraph stands alone.", "Another short paragraph follows it."]
