"""Exercise model selection and line confidence without the optional OCR runtime."""
import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw

from backend import rtl_ocr
from backend.extract import _complex_reasons, _core_text
from backend.rtl_worker import _page_language, read_page


def test_repeated_ghain_misread_as_nga_does_not_override_arabic_prose():
    text = "فوق الغابة غيمة تظلل الأشجار الكبيرة والحقول الخضراء."
    predictions = {"ara": (text, .88), "jawi": (text.replace("غ", "ڠ"), .98)}
    assert _page_language([(None, predictions)]) == "ara"


@pytest.mark.parametrize("text", ["ڤراهو کچيل ڤوتيه", "ڤراهو ملايو", "بوکو دالم"])
def test_jawi_words_or_letters_still_select_jawi(text):
    predictions = {"ara": ("فراهو", .94), "jawi": (text, .93)}
    assert _page_language([(None, predictions)]) == "jawi"


@pytest.mark.parametrize("weak_y, needs_review", [(950, False), (350, True)])
def test_weak_recognition_requires_review_only_for_retained_lines(tmp_path, monkeypatch, weak_y, needs_review):
    # Simulate identical weak results for an excluded page number and a body line.
    pixels = Image.new("L", (700, 1000), 255)
    draw = ImageDraw.Draw(pixels)
    draw.rectangle((75, 125, 620, 164), fill=0)
    draw.rectangle((330, weak_y, 370, weak_y + 24), fill=0)
    predictions = iter([("في صباح جميل", .92), ("هه", .26)])
    result = read_page(pixels, {"ara": lambda _: next(predictions)})
    monkeypatch.setattr(rtl_ocr, "_read", lambda *_: result)
    with fitz.open() as doc:
        page = doc.new_page(width=700 * 72 / 220, height=1000 * 72 / 220)
        lines = rtl_ocr.recognize(page, ["ara"], tmp_path)
        assert [line["_logical"] for line in lines] == [True, False]
        body = [line for line in lines if _core_text(line, page)]
        reasons = _complex_reasons(page, body, None)
        assert ("right-to-left text requiring reading-order review" in reasons) is needs_review
