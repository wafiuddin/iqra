"""Synthetic PDF regressions for mixed navigation and multi-column indexes."""
from collections import Counter
import re

import pymupdf as fitz

from backend.contents import CONTENTS_HEADING, destination_page, extract_contents, extract_index
from backend.extract import _lines, _ordered_lines


def mixed_contents(tmp_path):
    doc = fitz.open()
    for _ in range(12):
        doc.new_page(width=500, height=700)
    page = doc[0]
    page.insert_text((155, 85), "C O N T E N T", fontsize=20)
    rows = [("Chronology of the Harbour", "iii", 145, None),
            ("Foreword by Morgan Vale", "v", 180, None),
            ("Prologue", "vii", 215, None),
            ("EXPEDITION NOTES", "1", 250, 8),
            ("Appendices", None, 285, 9),
            ("Appendix 1: Navigating through", "3", 320, 10),
            ("Bibliography", "9", 390, None)]
    for title, folio, y, target in rows:
        page.insert_text((55, y), title, fontsize=11)
        if title.startswith("Appendix 1"):
            page.insert_text((110, y + 15), "the northern passage", fontsize=11)
        if folio:
            page.insert_text((440, y + (15 if title.startswith("Appendix 1") else 0)), folio, fontsize=11)
        if target:
            # Deliberately annotate the caption only, not the detached folio.
            page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(53, y - 14, 300, y + (19 if title.startswith("Appendix 1") else 3)), "page": target - 1})
    doc.set_toc([[1, "CONTENT", 1], [1, "Chronology of the Harbour", 3],
                 [1, "FOREWORD", 5], [1, "PROLOGUE", 7], [1, "EXPEDITION NOTES", 8], [1, "APPENDICES", 9]])
    source = tmp_path / "mixed.pdf"
    doc.save(source)
    doc.close()
    # A raw FitR GoTo action is exposed as LINK_NAMED/string-page by MuPDF.
    doc = fitz.open(source)
    link = doc[0].get_links()[0]
    doc.xref_set_key(link["xref"], "A", f"<</S/GoTo/D[{doc.page_xref(7)} 0 R/FitR 0 0 500 700]>>")
    finished = tmp_path / "mixed-fitr.pdf"
    doc.save(finished)
    doc.close()
    return finished


def test_mixed_linked_rows_keep_captions_folios_and_verified_outline_destinations(tmp_path):
    with fitz.open(mixed_contents(tmp_path)) as doc:
        page = doc[0]
        lines = _lines(page.get_text("dict"))
        assert CONTENTS_HEADING.fullmatch("CONTENT")
        assert CONTENTS_HEADING.fullmatch("C O N T E N T")
        result = extract_contents(doc, page, lines)
        assert result["entries"] == 7 and result["linked"] == 6
        assert result["blocks"][0]["text"] == "CONTENT"
        rows = [block for block in result["blocks"] if block["type"] == "toc-entry"]
        assert [(row["text"], row.get("page_label"), row.get("target_page")) for row in rows] == [
            ("Chronology of the Harbour", "iii", 3), ("Foreword by Morgan Vale", "v", 5),
            ("Prologue", "vii", 7), ("EXPEDITION NOTES", "1", 8), ("Appendices", None, 9),
            ("Appendix 1: Navigating through the northern passage", "3", 10), ("Bibliography", "9", None)]
        normalize = lambda value: "".join(char for char in value if char.isalnum())
        native = normalize(" ".join(line["text"] for line in lines))
        recovered = normalize(" ".join(block["text"] + " " + block.get("page_label", "") for block in result["blocks"]))
        assert native == recovered
        link = page.get_links()[0]
        assert link["kind"] == fitz.LINK_NAMED and isinstance(link["page"], str)
        assert destination_page(doc, link) == 8


def test_ambiguous_outline_titles_never_create_guessed_links(tmp_path):
    with fitz.open(mixed_contents(tmp_path)) as doc:
        doc.set_toc(doc.get_toc() + [[1, "Foreword", 6]])
        page = doc[0]
        result = extract_contents(doc, page, _lines(page.get_text("dict")))
        foreword = next(block for block in result["blocks"] if block["text"].startswith("Foreword"))
        assert foreword["page_label"] == "v" and "target_page" not in foreword
        assert result["linked"] == 5


def test_unmatched_note_on_partly_linked_contents_still_falls_back(tmp_path):
    with fitz.open(mixed_contents(tmp_path)) as doc:
        doc[0].insert_text((55, 460), "Editorial note that is not a contents entry.", fontsize=11)
        result = extract_contents(doc, doc[0], _lines(doc[0].get_text("dict")))
        assert "fallback" in result and "blocks" not in result


def test_two_column_index_keeps_references_cross_references_and_subentries():
    doc = fitz.open()
    page = doc.new_page(width=500, height=700)
    page.insert_text((218, 70), "INDEX", fontsize=18)
    left = [(45, "A"), (45, "Atlas expedition, 1, 2,"), (65, "3, 5ff"),
            (45, "Navigation, see"), (65, "Ocean passages"),
            (45, "Oceans, 10ff"), (65, "currents, 11f."),
            (45, "Polar weather without folios"), (65, "and seasons")]
    right = [(270, "P"), (270, "Passages, 17n2, 18f"), (290, "coastal routes, 19ff"),
             (270, "Ships of the northern"), (290, "archipelago, 21"),
             (270, "Trade winds, 24-26")]
    # Interleave the two source columns to exercise spatial reading order.
    for index in range(max(len(left), len(right))):
        for column in (left, right):
            if index < len(column):
                x, text = column[index]
                page.insert_text((x, 130 + index * 14), text, fontsize=10)
    lines = _lines(page.get_text("dict"))
    columns = (250, 130)
    ordered = _ordered_lines(lines, columns)
    blocks = extract_index(page, ordered, heading_present=True, columns=columns)
    entries = [block for block in blocks if block["type"] == "index-entry"]
    assert [(block["text"], block["level"]) for block in entries] == [
        ("Atlas expedition, 1, 2, 3, 5ff", 1), ("Navigation, see Ocean passages", 1),
        ("Oceans, 10ff", 1), ("currents, 11f.", 2), ("Polar weather without folios and seasons", 1),
        ("Passages, 17n2, 18f", 1), ("coastal routes, 19ff", 2),
        ("Ships of the northern archipelago, 21", 1), ("Trade winds, 24-26", 1)]
    assert Counter(re.findall(r"\w+", " ".join(line["text"] for line in lines))) == Counter(
        re.findall(r"\w+", " ".join(block["text"] for block in blocks)))
    assert not any(block.get("target_page") for block in blocks)
    doc.close()


def test_cleanup_distinguishes_bottom_contents_and_index_rows_from_print_footers(tmp_path):
    from backend.extract import extract_document
    from backend.models import Settings

    source = tmp_path / "navigation.pdf"
    with fitz.open() as doc:
        for _ in range(3):
            doc.new_page(width=400, height=600)
        contents = doc[0]
        contents.insert_text((142, 80), "CONTENT", fontsize=17)
        for y, title, label, target in [(160, "Sea lanes", "1", 1), (290, "Further reading", "15", 1),
                                        (558, "Index", "27", 2)]:
            contents.insert_text((40, y), title, fontsize=11)
            contents.insert_text((343, y), label, fontsize=11)
            contents.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(38, y - 13, 220, y + 3), "page": target})
        contents.insert_text((20, 588), "Typeset.indd  1", fontsize=6)
        contents.insert_text((308, 588), "12/9/16  12:20 pm", fontsize=6)
        body = doc[1]
        body.insert_text((36, 120), "\n".join(["Wind and current shaped the voyage across the strait."] * 18),
                         fontsize=12)
        index = doc[2]
        index.insert_text((172, 76), "INDEX", fontsize=17)
        for i in range(7):
            y = 422 + 16 * i
            index.insert_text((40, y), f"Island group {i}, 26", fontsize=10)
            index.insert_text((226, y), f"Wind patterns {i}, 23" + ("," if i == 6 else ""), fontsize=10)
        index.insert_text((40, 534), "Lighthouse, 33", fontsize=10)
        index.insert_text((243, 534), "108", fontsize=10)
        doc.set_toc([[1, "Content", 1], [1, "Sea lanes", 2], [1, "Index", 3]])
        doc.save(source)
    book = extract_document(str(source), str(tmp_path / "assets"), Settings().model_dump())
    blocks = [b for chapter in book["chapters"] for b in chapter["blocks"]]
    rows = [(b["text"], b.get("page_label")) for b in blocks if b["type"] == "toc-entry"]
    assert rows == [("Sea lanes", "1"), ("Further reading", "15"), ("Index", "27")]
    entries = [b["text"] for b in blocks if b["type"] == "index-entry"]
    assert "Lighthouse, 33" in entries and "Wind patterns 6, 23, 108" in entries
    assert not any("Typeset" in b["text"] or "12:20" in b["text"] for b in blocks)
