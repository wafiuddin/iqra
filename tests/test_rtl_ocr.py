"""Synthetic image-only Arabic and Malay Jawi pages, using the local OCR engines."""
from pathlib import Path

import pymupdf as fitz
import pytest

from backend import rtl_ocr, storage
from backend.extract import extract_document, _paragraphs
from backend.metadata import detect_document_metadata
from backend.models import Settings

SAMPLES = {
    "ara": ("ar", [
        "في صباح يوم جميل ذهب الأطفال إلى المدرسة.",
        "جلس المعلم في المكتبة يقرأ كتابا عن الحياة.",
        "كانت الطيور تغني فوق الأشجار الجميلة.",
        "في سنة 2025 قرأنا ثلاثة كتب جديدة.",
    ]),
    "jawi": ("ms-Arab", [
        "ڤد ڤاݢي هاري کمي ممباچ بوکو د ڤرڤوستاکاءن.",
        "اورڠ ملايو منوليس دالم توليسن جاوي.",
        "ساي سوک ممباچ بوکو چريتا برسام کاون ساي.",
        "کامي برڤݢڠ تاڠن د حالامن رومهڽ.",
    ]),
}


def scan(path: Path, tag: str, lines: list):
    with fitz.open() as source, fitz.open() as image_pdf:
        page = source.new_page(width=630, height=440)
        spare, _ = page.insert_htmlbox(
            fitz.Rect(28, 68, 600, 410),
            f'<div lang="{tag}" dir="rtl">' + '<br/>'.join(lines) + '</div>',
            css='body,div {font-size: 25pt; line-height:1.8; text-align:right;}',
        )
        assert spare >= 0
        pixels = page.get_pixmap(dpi=200, colorspace=fitz.csGRAY, alpha=False)
        target = image_pdf.new_page(width=630, height=440)
        target.insert_image(target.rect, pixmap=pixels)
        assert not target.get_text().strip()
        image_pdf.save(path, deflate=True)


@pytest.mark.parametrize("language", ["ara", "jawi"])
@pytest.mark.parametrize("automatic", [False, True])
def test_printed_scan_keeps_logical_words_numbers_and_jawi_letters(tmp_path, language, automatic):
    if not storage.RTL_PYTHON.is_file() or not storage.resolve_ocr_language(language):
        pytest.skip("Install the Arabic and Jawi runtime with scripts/bootstrap_tools.py")
    tag, source = SAMPLES[language]
    path = tmp_path / 'printed.pdf'
    scan(path, tag, source)
    settings = Settings(ocr_language="auto" if automatic else language, cover_page=None).model_dump()
    result = extract_document(str(path), str(tmp_path / 'assets'), settings)
    assert result["metadata"]["language"] == tag
    assert result["stats"]["ocr_pages"] == 1
    assert result["stats"]["preserved_pages"] == 0
    blocks = [b for chapter in result["chapters"] for b in chapter["blocks"]]
    assert all(b["type"] == "paragraph" and b["source_page"] == 1 for b in blocks)
    assert " ".join(b["text"] for b in blocks).split() == " ".join(source).split()
    assert {"ocr_review", "rtl_review"} <= {w["code"] for w in result["warnings"]}


def test_uncertain_rtl_page_preserves_original_in_automatic_mode(tmp_path, monkeypatch):
    tag, lines = SAMPLES["jawi"]
    path = tmp_path / "uncertain.pdf"
    scan(path, tag, lines)
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    (tmp_path / "jawi.mlmodel").touch()
    for module in (storage, rtl_ocr):
        monkeypatch.setattr(module, "RTL_PYTHON", path)
    monkeypatch.setattr(rtl_ocr, "_read", lambda *_: {
        "lines": [((95, 240, 1380, 330), lines[0])], "code": "jawi", "uncertain": True,
    })
    settings = Settings(ocr_language="jawi", cover_page=None).model_dump()
    result = extract_document(str(path), str(tmp_path / 'assets'), settings)
    assert result["stats"]["preserved_pages"] == 1
    assert result["chapters"][0]["blocks"][0]["type"] == "image"
    assert "rtl_review" in {w["code"] for w in result["warnings"]}


def test_wrap_uses_the_right_margin_in_arabic_prose():
    def line(text, x, y):
        return {"bbox": (x, y, 520, y + 20), "size": 20, "text": text, "block": y,
                "_ocr": True, "runs": [{"text": text}]}
    lines = [line("في صباح يوم جميل ذهب الأطفال", 55, 80), line("إلى المدرسة.", 350, 112)]
    lines[1]["size"] = 12  # A short tail can have a much smaller ink box.
    blocks = _paragraphs(lines, 1, 20, {})
    assert [b["text"] for b in blocks] == ["في صباح يوم جميل ذهب الأطفال إلى المدرسة."]


@pytest.mark.parametrize("tag, title, byline, author", [
    ("ar", "رحلة إلى المدرسة", "تأليف أحمد حسن", "أحمد حسن"),
    ("ms-Arab", "چريتا اورڠ ملايو", "اوليه محمد علي", "محمد علي"),
])
def test_automatic_finds_scanned_title_and_byline_on_page_three(tag, title, byline, author):
    if not storage.resolve_ocr_language("ara+jawi"):
        pytest.skip("Install both Arabic-script models for automatic selection")
    with fitz.open() as original, fitz.open() as scanned:
        page = original.new_page(width=600, height=800)
        for y, size, line in [(140, 36, title), (270, 23, byline)]:
            page.insert_htmlbox(fitz.Rect(40, y, 560, y + 115), f'<div lang="{tag}" dir="rtl">{line}</div>',
                                css=f'div {{font-size:{size}pt; line-height:1.6; text-align:center;}}')
        pixels = page.get_pixmap(dpi=200, colorspace=fitz.csGRAY, alpha=False)
        scanned.new_page()
        scanned.new_page()
        target = scanned.new_page(width=600, height=800)
        target.insert_image(target.rect, pixmap=pixels)
        assert not target.get_text().strip()
        found = detect_document_metadata(scanned, Settings().model_dump(), "Scanned.pdf")
    assert found["search"]["stop_reason"] == "found"
    for field, value in [("title", title), ("author", author)]:
        assert found[field]["value"] == value
        assert found[field]["page"] == 3
        assert found[field]["source"] == "ocr"
