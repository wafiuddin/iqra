"""Right-aligned title pages with a damaged invisible search layer."""
import pymupdf as fitz
import pytest

from backend import metadata


TITLE = "LIGHT ACROSS NORTHERN SEAS"
SUBTITLE = "A Study of the Winter Winds on the Coast"
AUTHORS = "Hana Tan and Victor Ellis"
ROWS = [
    ("LIGHT", 38, 110), ("ACROSS", 38, 158),
    ("NORTHERN", 38, 206), ("SEAS", 38, 254),
    (SUBTITLE, 20, 326), (AUTHORS, 22, 432), ("Harbour Lights Press", 13, 656),
]


def draw(page, *, invisible=False, damaged=False, shift=False, credit=True):
    for i, (text, size, y) in enumerate(ROWS):
        if not credit and text == AUTHORS:
            continue
        if damaged:
            text = {0: "L(IGHT", 4: "?/!" + SUBTITLE, 5: "Hana Tan and VIctor Ellis"}.get(i, text)
        right = 450 if shift and i == 4 else 510
        x = right - fitz.get_text_length(text, fontsize=size)
        page.insert_text((x, y), text, fontsize=size, render_mode=3 if invisible else 0)


def scan(*, damaged=True, invisible=True):
    doc = fitz.open()
    page = doc.new_page(width=560, height=800)
    with fitz.open() as original:
        image = original.new_page(width=560, height=800)
        draw(image)
        page.insert_image(page.rect, pixmap=image.get_pixmap(dpi=200))
    draw(page, invisible=invisible, damaged=damaged)
    return doc


def test_right_aligned_title_and_subtitle_keep_their_credit():
    with fitz.open() as doc:
        draw(doc.new_page(width=560, height=800))
        result = metadata.detect_document_metadata(doc, {"ocr": "off"})
    assert result["title"]["value"] == TITLE + ": " + SUBTITLE
    assert result["author"]["value"] == AUTHORS
    assert result["author"]["confidence"] == "low"


@pytest.mark.parametrize("shift,credit", [(True, True), (False, False)])
def test_separated_caption_or_missing_credit_cannot_extend_a_display_title(shift, credit):
    with fitz.open() as doc:
        draw(doc.new_page(width=560, height=800), shift=shift, credit=credit)
        result = metadata.detect_document_metadata(doc, {"ocr": "off"})
    assert result["title"]["value"] == TITLE


def test_retry_a_noisy_hidden_layer_only_if_new_ocr_agrees_with_printed_evidence():
    if not metadata.resolve_ocr_language("eng"):
        pytest.skip("English OCR unavailable")
    with scan() as doc:
        assert len("".join(doc[0].get_text().splitlines())) >= 100
        found = metadata.detect_document_metadata(doc, {"ocr_language": "eng"})
    assert found["title"]["value"] == TITLE + ": " + SUBTITLE
    assert found["author"]["value"] == AUTHORS
    assert found["title"]["source"] == found["author"]["source"] == "ocr"
    assert found["title"]["page"] == found["author"]["page"] == 1


@pytest.mark.parametrize("damaged,invisible,mode", [
    (False, True, "auto"), (True, False, "auto"), (True, True, "off")
])
def test_clean_hidden_visible_or_opted_out_layers_are_not_replaced(monkeypatch, damaged, invisible, mode):
    calls = []
    monkeypatch.setattr(metadata, "_ocr_lines", lambda *args: calls.append(args))
    with scan(damaged=damaged, invisible=invisible) as doc:
        result = metadata.detect_document_metadata(doc, {"ocr": mode})
    assert not calls
    assert result["title"]["source"] == "page_text"
    if not damaged:
        assert result["title"]["value"] == TITLE + ": " + SUBTITLE
        assert result["author"]["value"] == AUTHORS


@pytest.mark.parametrize("case", ["unrelated title", "different byline", "noisy", "incomplete"])
def test_unconfirmed_retry_preserves_the_original_suggestions(monkeypatch, case):
    with fitz.open() as fresh:
        page = fresh.new_page(width=560, height=800)
        draw(page)
        retry = metadata._page_lines(page, page.get_text("dict"))
    if case == "unrelated title":
        for line, word in zip(retry, "SUNSHINE OVER MOUNTAIN LAKES".split()):
            line["text"] = word
    elif case == "different byline":
        retry[5]["text"] = "Clara Jones and Charles Black"
    elif case == "noisy":
        retry[0]["text"] = "L|GHT"
    else:
        retry = retry[:4] + [retry[5]]
    calls = []

    def ocr(*args):
        calls.append(True)
        return retry

    monkeypatch.setattr(metadata, "resolve_ocr_language", lambda *_: "eng")
    monkeypatch.setattr(metadata, "_ocr_lines", ocr)
    with scan() as doc:
        original = metadata.detect_document_metadata(doc, {"ocr": "off"})
        found = metadata.detect_document_metadata(doc)
    assert calls == [True]
    assert found == original
