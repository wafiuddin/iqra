"""Local second reads of suspect lines in an already recovered English scan."""
import pytest
import pymupdf as fitz

from backend import scan_review, scan_text
from backend.storage import ocr_directory, resolve_ocr_language


def row(text):
    return {"text": text, "bbox": (20, 20, 360, 42)}


def review(monkeypatch, text, source, *readings):
    calls = []

    def reread(page, line, dpi, tessdata, thin=False):
        calls.append((dpi, thin))
        return readings[len(calls) - 1]

    monkeypatch.setattr(scan_review, "_read_line", reread)
    lines = [row(text)]
    result = scan_review.review_rows(None, lines, source, None)
    assert lines[0]["text"] == text
    return result[0]["text"], calls


def test_space_needs_original_context_and_a_new_reading(monkeypatch):
    old = "A view of the quiet bay."
    fresh = "A view ofthe quiet bay."
    fixed, calls = review(monkeypatch, fresh, old, fresh, old)
    assert fixed == old
    assert calls == [(210, False), (400, True)]
    assert review(monkeypatch, fresh, old, fresh, fresh)[0] == fresh
    assert review(monkeypatch, fresh, "He spoke of the stars.")[1] == []
    assert review(monkeypatch, fresh, old + " Sometimes ofthe remains.")[1] == []


def test_keep_names_hyphenation_and_ambiguous_breaks(monkeypatch):
    text = "We have seen the artist Mira here."
    assert review(monkeypatch, text, "We have seen the artist Mir a here.", text, text)[0] == text
    assert review(monkeypatch, text, "We have seen the artist Mi-ra here.")[1] == []
    source = "The artist Mi ra here. The artist Mir a here."
    assert review(monkeypatch, text, source)[1] == []


def test_correction_preserves_original_case_spacing_and_punctuation(monkeypatch):
    fixed, calls = review(monkeypatch, "We met d stranger,  at dawn.", "Old damaged column.",
                          "We met a stranger at dawn", "We met a stranger, af dawn.")
    assert fixed == "We met a stranger,  at dawn."
    assert calls == [(210, False), (355, False)]
    assert not scan_text.suspicious_prose([row(fixed)])


def test_source_layer_can_supply_one_of_two_matching_reads(monkeypatch):
    text = "By night } return to the sea."
    old = "By night I return to the sea."
    assert review(monkeypatch, text, old, text, old)[0] == old
    assert review(monkeypatch, text, "", text, old)[0] == text


def test_keep_conflicting_and_bracketed_readings(monkeypatch):
    text = "We met d stranger yesterday."
    assert review(monkeypatch, text, "", "We met a stranger.", "We met I stranger.")[0] == text
    assert review(monkeypatch, text, "", "We saw a stranger.", "We saw a stranger.")[0] == text
    text = "We saw the [same| bird again."
    retry = "We saw the saved bird again."
    assert review(monkeypatch, text, "", retry, retry)[0] == text
    assert scan_text.suspicious_prose([row(text)])


@pytest.mark.parametrize("text", [
    "A smooth line, even with an ordinary apostrophe.",
    "The 1st settlers entered the valley.",
    "The box measured 45 cm in length.",
    "One 1kg parcel arrived late today.",
    "Labels B3 and A1 are shown in [brackets].",
    "We should keep [quoted text] intact.",
    "A short heading", "1a", "3. Results", "It is 11:30 a.m. here.",
])
def test_ordinary_prose_and_short_labels_are_quiet(text):
    assert not scan_text.suspicious_prose([row(text)])


@pytest.mark.parametrize("text", [
    "We walked to d quiet hill.",
    "We had 1hat map in the morning.",
    "I saw the room } thought was closed.",
    "Our coas| has many islands in the bay.",
])
def test_uncertain_readings_are_flagged_only_in_prose(text):
    assert scan_text.suspicious_prose([row(text)])
    assert not scan_text.suspicious_prose([dict(row(text), _scan_margin=True)])


def test_failed_or_expensive_optional_reads_cannot_lose_a_page(monkeypatch):
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("Local reader unavailable")

    monkeypatch.setattr(scan_review, "_read_line", fail)
    lines = [row("The boat crossed d wide bay.") for _ in range(25)]
    assert scan_review.review_rows(None, lines, "", None) == lines
    assert len(calls) == 4


def test_auto_recovery_runs_line_validation_before_building_runs(monkeypatch):
    clean = "The birds circled the shore of the lake above the trees."
    packed = clean.replace("of the", "ofthe")
    monkeypatch.setattr(scan_text, "read_layer", lambda *_: [row(packed)])
    monkeypatch.setattr(scan_review, "_read_line", lambda *args, **kwargs: clean)
    recovered, = scan_text.replacement(object(), clean, "eng", 0, None)
    assert recovered["text"] == clean
    assert recovered["runs"] == [{"text": clean}]


@pytest.mark.skipif(not resolve_ocr_language("eng"), reason="Needs English recognition data")
def test_actual_rendered_line_and_limits():
    with fitz.open() as doc:
        page = doc.new_page(width=440, height=600)
        text = "A walk along the river in spring."
        page.insert_text((20, 38), text, fontsize=14)
        for dpi, thin in [(210, False), (400, True)]:
            assert "along the river" in scan_review._read_line(page, row(text), dpi, ocr_directory(), thin)
        assert not scan_review._read_line(page, {"bbox": (5, 5, 430, 550)}, 210, ocr_directory())


def test_preserve_other_letters_when_readings_disagree_with_the_target(monkeypatch):
    text = "They saw 1hat crowd yesterday."
    retry = "They saw this crowd yesterday."
    assert review(monkeypatch, text, retry, retry, retry)[0] == text
