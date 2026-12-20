import pymupdf as fitz
import pytest
from PIL import Image

from backend import line_review, storage
from backend.extract import _paragraphs
from backend.models import Settings
from test_api import client
from test_scan_cleanup import scan


def row(text, top=60, number=1):
    return dict(text=text, bbox=(50, top, 354, top + 26), size=26, width=480, height=620,
                block=number, _logical=True, _ocr=True, _scan_cleanup=True, runs=[dict(text=text)])


def test_deskew_does_not_swallow_a_completed_rtl_sentence():
    first = row("ساي ممباچ بوکو دالم بيليق ساي.")
    after = row("کامي برچريتا تنتڠ کاون يڠ بايق.", 102, 2)
    assert len(_paragraphs([first, after], 1, 26, {})) == 2
    assert len(_paragraphs([dict(first, _scan_cleanup=False), after], 1, 26, {})) == 1
    close = row(after["text"], 95, 2)
    assert len(_paragraphs([first, close], 1, 26, {})) == 1


@pytest.mark.parametrize("a,b,label", [
    ("Next bus 16", "Next bus 18", "numbers"),
    ("Meet Nila today", "Meet Nita today", "names"),
    ("في النهر قارب", "في النهر قَارب", "vowel marks"),
    ("ڤد وقتو ڤاݢي", "فد وقتو ڤاݢي", "dots"),
    ("la masuk ke rumah", "la masuk ke rumah", "similar"),
])
def test_disputed_text_is_flagged_not_substituted(a, b, label, monkeypatch):
    monkeypatch.setattr(line_review, "_read", lambda *args: (
        [row(a)], Image.new("L", (480, 620)), [row(b)]))
    saved = [dict(id="b", text="Start " + a + " end")]
    item, = line_review.compare(None, saved, "eng")["lines"]
    assert item["text"] == a and item["retry"] == b and label in item["reason"]
    assert item["image"].startswith("data:image/jpeg;base64,")
    assert saved[0]["text"] == "Start " + a + " end"


def test_skip_duplicates_incomplete_words_overlaps_and_manual_edits(monkeypatch):
    rows = [row(t) for t in ("Open late", "Open late", "The red book", "red book",
                             "a new idea", "The food", "label", "A small cat")]
    blocks = [dict(id="b", text="Open late The red book a new ideal The food label A black cat"),
              dict(id="c", text="label")]
    monkeypatch.setattr(line_review, "_read", lambda *a: (rows, Image.new("L", (480, 620)), []))
    report = line_review.compare(None, blocks, "eng")
    assert len(report["lines"]) == 1 and report["lines"][0]["text"] == "The food"
    assert report["skipped"] == len(rows) - 1


def test_ambiguous_or_distant_second_readings_are_not_offered():
    current = row("There were 18 candles.")
    other = row("There were 16 candles.")
    assert line_review._alternative(current, [other, row("There were 19 candles.")]) is None
    assert line_review._alternative(current, [row(other["text"], 300)]) is None
    assert line_review._alternative(current, [dict(other, _logical=False)]) is None


def test_matching_english_pronouns_need_no_correction():
    for phrase in ("I came along.", "It was cold outside."):
        assert not line_review._reason(phrase, phrase)


def test_older_disputes_reproduce_with_numbers_and_names(client):
    if not storage.resolve_ocr_language("eng"):
        pytest.skip("English OCR not installed")
    from backend import main
    from backend.extract import extract_document
    book = main.new_book("bakery.pdf", Settings(cover_page=None).model_dump())
    directory = storage.book_dir(book["id"])
    source = directory / "source.pdf"
    with fitz.open() as doc:
        scan(doc, "eng", -5)
        doc.save(source)
    original = source.read_bytes()
    result = extract_document(str(source), str(directory / "assets"), book["settings"],
                              known_metadata={"title": "Winter"})
    book.update(result, status="ready", progress=100)
    url = "/api/books/" + book["id"] + "/line-review"
    storage.save_book(book)
    before = (directory / "book.json").read_bytes()
    params = dict(page=1, updated_at=book["updated_at"])
    assert client.post(url, json=dict(params, page=2)).status_code == 409
    assert client.post(url, json=dict(params, updated_at="stale")).status_code == 409
    assert client.post(url, json=dict(params, page=0)).status_code == 422
    result = client.post(url, json=params).raise_for_status().json()
    assert len(result["lines"]) == 6
    numbered = next(l for l in result["lines"] if l["number"] == 3)
    assert "10" in numbered["text"] and "numbers" in numbered["reason"]
    assert "to cross" in numbered["retry"]
    assert source.read_bytes() == original and before == (directory / "book.json").read_bytes()
    assert {p.name for p in directory.iterdir()} == {"assets", "source.pdf", "book.json"}


def test_ocr_off_and_linked_paragraphs_are_ineligible():
    book = dict(warnings=[dict(code="ocr_review", pages=[1])], updated_at="today",
                settings=dict(ocr="off"), chapters=[dict(blocks=[dict(
                    type="paragraph", source_page=1, runs=[dict(note_id="note-1-2")])])])
    request = line_review.LineReviewRequest(page=1, updated_at="today")
    with pytest.raises(ValueError, match="recognized text"):
        line_review.review(book, request)
    book["settings"]["ocr"] = "auto"
    with pytest.raises(ValueError, match="No editable"):
        line_review.review(book, request)
