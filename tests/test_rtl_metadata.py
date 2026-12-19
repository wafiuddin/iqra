"""Explicit RTL contributor credits; these tests do not claim OCR accuracy."""

import unicodedata

import pymupdf
import pytest

from backend import metadata


def line(text, y=280, size=18):
    return {"text": text, "size": size, "bbox": (120, y, 480, y + size),
            "centered": True, "width": 600, "height": 800, "dir": (1, 0)}


@pytest.mark.parametrize("label,name", [
    ("تأليف", "أحمد محمد علي"),
    ("تاليف", "عبد الله بن أحمد بن محمد"),
    ("بقلم", "الجاحظ"),
    ("المؤلف", "محمد بن عبد الله"),
    ("المؤلفة", "فاطمة أحمد"),
    ("اوليه", "محمد بن عبدالله"),
    ("تَأْلِيف", "أَحْمَد مُحَمَّد عَلِيّ"),
    ("تــأليــف", "أحمد محمد علي"),
    ("ﺗﺄﻟﻴﻒ", "ﺃﺣﻤﺪ ﻣﺤﻤﺪ ﻋﻠﻲ"),
])
def test_explicit_inline_rtl_byline_preserves_the_printed_name(label, name):
    credit = metadata._credit([line(label + ": " + name)])
    assert credit == ("author", unicodedata.normalize("NFKC", name),
                      unicodedata.normalize("NFKC", label + ": " + name), "high")
    assert not metadata._looks_title(line(metadata._clean(label + " " + name)))


@pytest.mark.parametrize("label", ["تأليف", "بقلم", "المؤلف:", "اوليه"])
def test_separate_label_uses_only_the_nearby_name(label):
    assert metadata._credit([line(label), line("أحمد محمد علي", y=310)]) == (
        "author", "أحمد محمد علي", label + " أحمد محمد علي", "high")
    assert metadata._credit([line(label), line("أحمد محمد علي", y=430)]) is None
    assert not metadata._looks_title(line(label))


@pytest.mark.parametrize("text", [
    "أحمد محمد علي",
    "محمد بن عبدالله",
    "هذا الكتاب يشرح تاريخ المدينة",
    "هذه رحلة إلى المدينة",
    "اوليهن محمد بن عبدالله",  # This is not the exact author label.
])
def test_unlabelled_rtl_lines_do_not_become_guessed_authors(text):
    title = line("رحلة إلى المدينة", y=130, size=32)
    group = {"lines": [title], "main_line": title, "text": title["text"]}
    assert not metadata._looks_author(text)
    assert metadata._credit([title, line(text)], group) is None


@pytest.mark.parametrize("text", [
    "المؤلف يشرح تاريخ المدينة",
    "اوليه سباب ايت",
    "تأليف هذا الكتاب",
    "بقلم أحمد محمد؟",
    "تأليف أحمد محمد،",
    "تأليف أحمد ١٢",
    "تأليف أحمد محمد.",
    "تأليفات أحمد محمد",  # A different word is not the explicit label.
])
def test_sentence_fragments_and_non_name_values_are_not_credits(text):
    assert metadata._credit([line(text)]) is None


@pytest.mark.parametrize("byline", ["تأليف أحمد محمد علي", "اوليه محمد بن عبدالله"])
def test_metadata_pipeline_keeps_title_separate_and_records_native_evidence(monkeypatch, byline):
    # Inject already-extracted Unicode lines: font encoding and OCR recognition
    # are separate stages, while title grouping and attribution run unchanged.
    lines = [line("رحلة إلى المدينة", y=130, size=32), line(byline)]
    monkeypatch.setattr(metadata, "_page_lines", lambda page, data: lines)
    with pymupdf.open() as doc:
        doc.new_page(width=600, height=800)
        found = metadata.detect_document_metadata(doc, {"ocr": "off"})
    assert found["title"]["value"] == "رحلة إلى المدينة"
    assert found["author"] == {
        "value": byline.split(" ", 1)[1], "source": "page_text", "confidence": "high",
        "page": 1, "evidence": byline,
    }
    assert found["search"]["stop_reason"] == "found"


def test_existing_latin_byline_behaviour_is_preserved():
    assert metadata._credit([line("by e. e. cummings")])[1] == "e. e. cummings"
    assert metadata._credit([line("By the time we reached the river")]) is None
    assert metadata._credit([line("Edited by Jane Rivers")])[:2] == ("editor", "Jane Rivers")
