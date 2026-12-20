"""Contents and index reconstruction against genuine PDF geometry/navigation."""
from collections import Counter
import io
import re

import pymupdf as fitz
import pytest
from PIL import Image

from backend.contents import destination_page, extract_contents, extract_index
from backend.extract import _lines, _ordered_lines, extract_document
from backend.models import Chapter


def native_lines(page):
    return _lines(page.get_text("dict"))


def all_blocks(result):
    return [block for chapter in result["chapters"] for block in chapter["blocks"]]


def make_contents(tmp_path, *, links=True, inline=False, illustration=False):
    doc = fitz.open()
    for _ in range(5):
        doc.new_page(width=500, height=700)
    page = doc[0]
    page.insert_text((55, 85), "Contents", fontsize=22)
    entries = [("Preface", "vii", 1, 55), ("Chapter One", "3", 2, 55),
               ("A nested introduction", "4", 2, 73), ("Chapter Two", "A-1", 4, 55)]
    for index, (title, label, target, left) in enumerate(entries):
        y = 140 + index * 55
        if inline:
            page.insert_text((left, y), title + " ........ " + label, fontsize=11)
        else:
            page.insert_text((left, y), title, fontsize=11)
            page.insert_text((430, y), label, fontsize=11)
        if links:
            page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(left - 2, y - 14, 465, y + 22), "page": target})
    if not inline:
        page.insert_text((55, 155), "A journey across the coast", fontsize=11)
    if illustration:
        raster = io.BytesIO()
        Image.new("RGB", (120, 80), "#123456").save(raster, format="PNG")
        page.insert_image(fitz.Rect(55, 430, 250, 560), stream=raster.getvalue())
    for index in range(1, 5):
        doc[index].insert_text((55, 120), f"Body page {index + 1}. The traveller recorded every detail of the long journey.", fontsize=11)
    path = tmp_path / "contents.pdf"
    doc.save(path)
    doc.close()
    return path


def convert(path, tmp_path, **settings):
    return extract_document(str(path), str(tmp_path / "assets"), {"cover_page": None, **settings})


def test_linked_contents_keep_wrapped_titles_labels_and_indentation(tmp_path):
    path = make_contents(tmp_path)
    result = convert(path, tmp_path)
    rows = [block for block in all_blocks(result) if block["type"] == "toc-entry"]
    assert [(row["text"], row["page_label"], row["target_page"]) for row in rows] == [
        ("Preface A journey across the coast", "vii", 2),
        ("Chapter One", "3", 3), ("A nested introduction", "4", 3), ("Chapter Two", "A-1", 5)]
    assert [row["level"] for row in rows] == [1, 1, 2, 1]
    assert result["stats"]["preserved_pages"] == 0
    for chapter in result["chapters"]:
        Chapter.model_validate(chapter)
    assert not any(warning["code"] == "links_review" for warning in result["warnings"])


def test_fitr_destination_uses_page_object_reference_not_string_offset(tmp_path):
    path = make_contents(tmp_path)
    doc = fitz.open(path)
    link = doc[0].get_links()[0]
    doc.xref_set_key(link["xref"], "A", f"<</S/GoTo/D[{doc.page_xref(3)} 0 R/FitR 0 0 500 700]>>")
    changed = tmp_path / "fitr.pdf"
    doc.save(changed)
    doc.close()
    with fitz.open(changed) as doc:
        link = doc[0].get_links()[0]
        assert destination_page(doc, link) == 4
        # This MuPDF exposes FitR as a named link with a one-based string page.
        assert destination_page(doc, {"kind": fitz.LINK_NAMED, "page": "4"}) is None
        assert destination_page(doc, {"kind": fitz.LINK_URI, "uri": "https://example.com/4"}) is None


def test_spaced_leaders_roman_prefixes_and_title_only_named_links(tmp_path):
    doc = fitz.open()
    for _ in range(4):
        doc.new_page(width=500, height=700)
    page = doc[0]
    page.insert_text((55, 85), "Contents", fontsize=22)
    for index, (prefix, title, label) in enumerate([( "I", "The First Journey", "3"),
            ("II", "The Second Journey", "9"), ("III", "The Final Journey", "21")]):
        y = 150 + index * 40
        page.insert_text((55, y), prefix, fontsize=11)
        page.insert_text((85, y), title + " . . . . . . . . . . . . . . . . . . . . " + label, fontsize=11)
        page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(53, y - 14, 180, y + 3), "page": index + 1})
    base = tmp_path / "named-base.pdf"
    doc.save(base)
    doc.close()
    doc = fitz.open(base)
    names = []
    for index, link in enumerate(doc[0].get_links()):
        name = f"chapter.{index + 1}"
        doc.xref_set_key(link["xref"], "A", f"<</S/GoTo/D({name})>>")
        names.append(f"({name})[{doc.page_xref(index + 1)} 0 R/XYZ 0 700 0]")
    doc.xref_set_key(doc.pdf_catalog(), "Names", "<</Dests<</Names[" + " ".join(names) + "]>>>>")
    path = tmp_path / "named-contents.pdf"
    doc.save(path)
    doc.close()
    with fitz.open(path) as doc:
        result = extract_contents(doc, doc[0], native_lines(doc[0]), heading_present=True)
        rows = [block for block in result["blocks"] if block["type"] == "toc-entry"]
        assert [(row["text"], row["page_label"], row["target_page"]) for row in rows] == [
            ("I The First Journey", "3", 2), ("II The Second Journey", "9", 3), ("III The Final Journey", "21", 4)]


@pytest.mark.parametrize("inline", [False, True])
def test_unlinked_contents_remain_readable_without_invented_page_offsets(tmp_path, inline):
    path = make_contents(tmp_path, links=False, inline=inline)
    result = convert(path, tmp_path)
    rows = [block for block in all_blocks(result) if block["type"] == "toc-entry"]
    assert len(rows) == 4
    assert [row["page_label"] for row in rows] == ["vii", "3", "4", "A-1"]
    assert not any(row.get("target_page") for row in rows)
    assert any(warning["code"] == "contents_unlinked" for warning in result["warnings"])


def test_partial_range_retains_verified_physical_destinations(tmp_path):
    result = convert(make_contents(tmp_path), tmp_path, start_page=1, end_page=1)
    rows = [block for block in all_blocks(result) if block["type"] == "toc-entry"]
    assert [row["target_page"] for row in rows] == [2, 3, 3, 5]
    assert result["stats"]["pages"] == 1 and result["stats"]["total_pages"] == 5
    assert all(block["source_page"] == 1 for block in all_blocks(result))


def test_continuation_requires_full_recognizable_rows_not_following_prose(tmp_path):
    with fitz.open(make_contents(tmp_path)) as doc:
        page = doc[0]
        lines = [line for line in native_lines(page) if line["text"] != "Contents"]
        assert extract_contents(doc, page, lines, continuing=True)["entries"] == 4
        assert extract_contents(doc, doc[1], native_lines(doc[1]), continuing=True) is None
        assert extract_contents(doc, page, lines) is None


def test_uncovered_contents_text_forces_safe_fallback(tmp_path):
    path = make_contents(tmp_path)
    doc = fitz.open(path)
    doc[0].insert_text((55, 380), "A special note that is outside every linked row.", fontsize=11)
    changed = tmp_path / "note.pdf"
    doc.save(changed)
    doc.close()
    result = convert(changed, tmp_path)
    assert not any(block["type"] == "toc-entry" for block in all_blocks(result))
    assert any(block["type"] == "image" and block["source_page"] == 1 for block in all_blocks(result))
    assert any(warning["code"] == "contents_review" for warning in result["warnings"])


def test_contents_illustration_is_never_discarded_by_semantic_recovery(tmp_path):
    result = convert(make_contents(tmp_path, illustration=True), tmp_path)
    first = [block for block in all_blocks(result) if block["source_page"] == 1]
    assert [block["type"] for block in first] == ["image"]
    assert (tmp_path / "assets" / first[0]["src"]).exists()


def test_facsimile_contents_keep_original_page_images(tmp_path):
    result = convert(make_contents(tmp_path), tmp_path, mode="facsimile")
    assert result["stats"]["preserved_pages"] == 5
    assert all(block["type"] == "image" for block in all_blocks(result))


def test_index_hanging_wraps_and_semantic_subentries_are_distinct(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=500, height=700)
    page.insert_text((55, 80), "Index", fontsize=22)
    rows = [(55, "A"), (55, "Alliance, 35, 36, 42,"), (73, "66, 71"),
            (64, "boycott of British"), (82, "Government, 44"),
            (64, "leaders talk with British"), (82, "Government, 48"),
            (55, "citizenship"), (64, "China demands on issue of, 24"),
            (64, "Malayan races, 55-56"), (55, "Clause 15 of the Johor"),
            (73, "Constitution of 1894,"), (73, "19n2"),
            (55, "Chronology, xvii-xxii"), (55, "Gates, 81")]
    for index, (left, text) in enumerate(rows):
        page.insert_text((left, 125 + index * 14), text, fontsize=10)
    lines = native_lines(page)
    blocks = extract_index(page, _ordered_lines(lines, None), heading_present=True)
    entries = [block for block in blocks if block["type"] == "index-entry"]
    assert [(block["text"], block["level"]) for block in entries] == [
        ("Alliance, 35, 36, 42, 66, 71", 1), ("boycott of British Government, 44", 2),
        ("leaders talk with British Government, 48", 2), ("citizenship", 1),
        ("China demands on issue of, 24", 2), ("Malayan races, 55-56", 2),
        ("Clause 15 of the Johor Constitution of 1894, 19n2", 1),
        ("Chronology, xvii-xxii", 1), ("Gates, 81", 1)]
    before = Counter(re.findall(r"\w+", " ".join(line["text"] for line in lines)))
    after = Counter(re.findall(r"\w+", " ".join(block["text"] for block in blocks)))
    assert before == after
    assert extract_index(page, lines, heading_present=False) is None
    doc.close()


def test_index_continuations_preserve_word_and_folio_hyphens():
    with fitz.open() as doc:
        page = doc.new_page(width=500, height=700)
        page.insert_text((55, 80), "Index", fontsize=22)
        rows = [(55, "Anak-"), (80, "anak, 22"), (55, "Buku, 34-"), (80, "36"),
                (55, "Extra-"), (80, "ordinary, 82"), (55, "Harbour, 92"),
                (55, "Lights, 100"), (55, "River, 155")]
        for index, (left, text) in enumerate(rows):
            page.insert_text((left, 125 + index * 14), text, fontsize=10,
                             fontname="heit" if left == 80 else "helv")
        lines = _ordered_lines(native_lines(page), None)
        entries = extract_index(page, lines, heading_present=True)
        assert [block["text"] for block in entries] == [
            "Index", "Anak-anak, 22", "Buku, 34-36", "Extraordinary, 82",
            "Harbour, 92", "Lights, 100", "River, 155",
        ]
        assert entries[1]["runs"][-1]["italic"]
        assert entries[2]["runs"][-1]["text"] == "36"
        assert all(block["text"] == "".join(run["text"] for run in block["runs"]) for block in entries)
