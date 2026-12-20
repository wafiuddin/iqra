"""An import must check its own result independently of the page classifier."""
import copy

import pymupdf as fitz
import pytest

from backend import extract, quality
from backend.models import Settings


def row(text, top=110):
    return {"text": text, "bbox": (45, top, 270, top + 10), "size": 18, "_ocr": True}


def test_line_order_check_preserves_deliberate_reordering_but_never_duplicates():
    left, right, bottom = row("left"), row("right"), row("last", 135)
    lines = [bottom, left, right]
    ordered = [right, left, bottom]
    assert quality.order(lines, ordered) is ordered
    assert quality.order(lines, [left, right, left]) == [left, right, bottom]


def test_prose_comparison_ignores_changes_in_punctuation_and_word_wrap():
    source = [row("The ﬁrst indepen-"), row("dent reader."), row("کوتا ٢")]
    paragraphs = [row("The first independent reader. کوتا ٢")]
    assert quality.check_prose(source, [], paragraphs) == (paragraphs, None)
    assert quality.check_prose(source, paragraphs, [row("The first independent reader.")]) == (paragraphs, "simple")
    assert quality.check_prose(source, [], paragraphs * 2) == ([], "source")


def test_high_density_of_unmapped_glyphs_is_a_problem_not_a_single_logo():
    assert quality.uncertain_encoding("A page of " + "\ue038" * 30)
    assert not quality.uncertain_encoding("Sea life \ue038 A field guide for the coast.")


def test_display_sheet_guard_does_not_override_body_or_native_text():
    info = dict(page_image=True, ocr=True, renewed=False, width=315)
    lines = [row("The Fields"), row("P. West", 210)]
    assert quality.display_sheet(info, lines, 11)
    assert not quality.display_sheet(info, [dict(line, size=11) for line in lines], 11)
    assert not quality.display_sheet(info, [dict(lines[0], _ocr=False), lines[1]], 11)
    assert not quality.display_sheet(dict(info, renewed=True), lines, 11)
    assert not quality.display_sheet(info, [dict(lines[0], _rtl_model="jawi"), lines[1]], 11)


def test_coverage_accounts_for_spans_and_intentionally_omitted_sheets():
    pages = [{"number": n} for n in range(8, 14)]
    chapters = [{"blocks": [{"source_page": 8, "source_end_page": 10}, {"source_page": 12}]}]
    assert quality.lost_pages(pages, chapters, {11}) == [13]


def convert(tmp_path):
    source = tmp_path / "layout.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((66, 110), "The market opens at seven and the first traders arrive early.")
        page.insert_text((66, 150), "There are nine vegetable stalls beside the town hall.")
        doc.save(source)
    return extract.extract_document(str(source), str(tmp_path / "assets"), Settings().model_dump(),
                                    known_metadata={"title": "Market Day"})


@pytest.mark.parametrize("failure", ["loss", "duplicate", "number"])
def test_import_discards_a_lossy_candidate_without_losing_editable_prose(tmp_path, monkeypatch, failure):
    def failed_format(blocks, *args):
        result = copy.deepcopy(blocks)
        if failure == "loss":
            return result[:-1]
        if failure == "duplicate":
            return result + [result[0]]
        result[0]["text"] = result[0]["text"].replace("seven", "five")
        return result
    monkeypatch.setattr(extract, "refine_structured_blocks", failed_format)
    result = convert(tmp_path)
    assert "text_recovered" in {w["code"] for w in result["warnings"]}
    text = " ".join(b["text"] for b in result["chapters"][0]["blocks"])
    assert text.count("market opens at seven") == text.count("nine vegetable stalls") == 1


def test_import_retains_source_lines_if_both_candidates_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "_paragraphs", lambda *args: [])
    result = convert(tmp_path)
    assert "text_review" in {w["code"] for w in result["warnings"]}
    assert len(result["chapters"][0]["blocks"]) == 2


def test_import_reinstates_unrepresented_sheet_with_its_page_number(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, "check_prose", lambda *args: ([], None))
    result = convert(tmp_path)
    assert result["stats"]["preserved_pages"] == 1
    assert (tmp_path / "assets/page-1.jpg").exists()
    assert result["chapters"][0]["blocks"][0]["source_page"] == 1
    assert "page_recovered" in {w["code"] for w in result["warnings"]}


def test_a_transposed_number_or_repeated_line_cannot_pass_on_character_counts():
    original = [row("The crossing is 43 miles long.")]
    swapped = [dict(row("The crossing is 34 miles long."), _structured=True)]
    assert quality.check_prose(original, original, swapped) == (original, "simple")
    assert quality.check_prose(original, original, [row("The crossing is 43 limes long.")]) == (original, "simple")


def three_sheets(tmp_path, **settings):
    source = tmp_path / "three.pdf"
    with fitz.open() as doc:
        for y, text in [(684, "Across the square there was a long queue stretching from the bakery"),
                        (245, "The clock tower overlooked the market."),
                        (102, "to the corner of the street.")]:
            doc.new_page().insert_text((55, y), text)
        doc.save(source)
    return extract.extract_document(str(source), str(tmp_path / "assets"), Settings(**settings).model_dump(),
                                    known_metadata={"title": "Market Day"})


def test_cross_page_join_cannot_hide_an_empty_middle_candidate(tmp_path, monkeypatch):
    check = quality.check_prose

    def empty_middle(lines, simple, formatted):
        if "clock tower" in lines[0]["text"]:
            return [], None
        return check(lines, simple, formatted)

    monkeypatch.setattr(quality, "check_prose", empty_middle)
    result = three_sheets(tmp_path)
    assert [k["source_page"] for c in result["chapters"] for k in c["blocks"]] == [1, 2, 3]
    assert next(w["pages"] for w in result["warnings"] if w["code"] == "page_recovered") == [2]


@pytest.mark.parametrize("mode", ["auto", "reflow"])
def test_failed_recognition_of_unmapped_glyphs_does_not_make_a_page_blank(tmp_path, monkeypatch, mode):
    read = extract._native_lines

    def unmapped(page, flags):
        lines = read(page, flags)
        if page.number == 1:
            lines[0]["text"] = lines[0]["runs"][0]["text"] = "\ue100" * 32
        return lines

    monkeypatch.setattr(extract, "_native_lines", unmapped)
    monkeypatch.setattr(extract, "resolve_ocr_language", lambda *a: "eng")
    monkeypatch.setattr(extract, "_recognize_page", lambda *a, **kw: [])
    result = three_sheets(tmp_path, mode=mode)
    blocks = [k for c in result["chapters"] for k in c["blocks"]]
    assert [(k["source_page"], k["type"]) for k in blocks] == [(1, "paragraph"), (2, "image"), (3, "paragraph")]
    assert "blank_pages_omitted" not in {w["code"] for w in result["warnings"]}
