"""Five original reading passages separate from the scan cleanup matrix."""
from itertools import accumulate
from time import monotonic
from xml.etree import ElementTree
from zipfile import ZipFile
import os

import pymupdf as fitz
import pytest

from backend import epub, line_review, storage
from backend.extract import extract_document
from backend.models import Settings
from test_scan_cleanup import _errors

# Authored as independent paragraphs so accidental joins are measurable.
PASSAGES = {
    "eng": [
        "Rosa kept a journal of the birds in her garden.",
        "On Tuesday she saw 48 swallows above the oak.",
        "Three small finches stayed to drink at the pond.",
        "Her brother Luis drew a robin on the last page.",
    ],
    "msa": [
        "Amir membeli dua biji mangga di pasar malam.",
        "Harga sebakul buah itu ialah 18 ringgit.",
        "Dia berkongsi buah itu dengan jirannya.",
        "Mereka duduk bersama di halaman rumah.",
    ],
    "ind": [
        "Dewi membersihkan rak buku di ruang tamu.",
        "Ia menemukan 36 kartu pos dari Bandung.",
        "Setiap kartu memiliki gambar yang berbeda.",
        "Sore itu Dewi menulis pesan untuk neneknya.",
    ],
    "ara": [
        "خرجت ليلى في الصباح إلى الميناء.",
        "كان في البحر 12 قاربا صغيرا.",
        "جلس أبي تحت شجرة على الشاطئ.",
        "شاهدنا الطيور تطير فوق الماء.",
    ],
    "jawi": [
        "ڤد هاري احد کامي ڤرݢي ک تامن.",
        "اديق ممباوا سبواه بوکو چريتا.",
        "کامي دودوق د باوه ڤوکوق بسر.",
        "ايبو ممباچ چريتا کڤد کامي.",
    ],
}


def printed_page(directory, code, *, sentences=None, size=24, naskh=False):
    source = directory / (code + ".pdf")
    with fitz.open() as original, fitz.open() as scan:
        page = original.new_page(width=620, height=402)
        for i, sentence in enumerate(sentences or PASSAGES[code]):
            y = 56 + i * 70
            if code in ("ara", "jawi"):
                css = f"body,div {{font-size:{size}pt;text-align:right}}"
                archive = None
                if naskh:
                    archive = fitz.Archive(str(storage.ROOT / "frontend/public/fonts"))
                    css += ("@font-face {font-family:Naskh;src:url(NotoNaskhArabic-Regular.otf)}"
                            "body,div {font-family:Naskh;line-height:1.45}")
                _, scale = page.insert_htmlbox(fitz.Rect(42, y, 575, y+62),
                                               f'<div dir="rtl">{sentence}</div>', css=css, archive=archive)
                assert scale == 1
            else:
                page.insert_text((52, y+28), sentence, fontsize=19)
        scan.new_page(width=620, height=402).insert_image(
            page.rect, pixmap=page.get_pixmap(dpi=192, colorspace=fitz.csGRAY))
        scan.save(source)
    return source


@pytest.mark.skipif(os.getenv("IQRA_SCAN_MATRIX") != "1", reason="Run both scan matrices together")
@pytest.mark.parametrize("code", PASSAGES)
def test_review_matrix(tmp_path, code):
    language = storage.resolve_ocr_language("auto")
    assert storage.resolve_ocr_language("+".join(PASSAGES)), "Install all five OCR models"
    source = printed_page(tmp_path, code)
    original = source.read_bytes()
    known = dict(title="The Reading Desk", author="Iqra Studio", language={
        "eng": "en", "msa": "ms", "ind": "id", "ara": "ar", "jawi": "ms-Arab"
    }[code])
    settings = Settings(cover_page=None).model_dump()
    start = monotonic()
    result = extract_document(str(source), str(tmp_path / "assets"), settings, known_metadata=known)
    converted = monotonic()
    blocks = [b for c in result["chapters"] for b in c["blocks"]]
    with fitz.open(source) as doc:
        assert doc[0].get_text() == ""
        report = line_review.compare(doc[0], blocks, language)
    reviewed = monotonic()
    expected = PASSAGES[code]
    observed = [b["text"] for b in blocks if b["type"] == "paragraph"]
    edits = _errors(" ".join(expected), " ".join(observed))
    saved = set(accumulate(len(text.split()) for text in observed[:-1]))
    printed = set(accumulate(len(text.split()) for text in expected[:-1]))
    images = result["stats"]["preserved_pages"]
    print(f"{code} {edits}/{len(' '.join(expected))} extra {len(saved-printed)} "
          f"missing {len(printed-saved)} images {images} import {converted-start:.2f}s "
          f"review {reviewed-converted:.2f}s aligned {len(report['lines'])}")
    assert not images and edits <= len(" ".join(expected)) * .06
    assert saved == printed
    reviewed_lines = sorted(report["lines"], key=lambda x: x["number"])
    assert [line["text"] for line in reviewed_lines] == observed
    hamza = [line["number"] for line in reviewed_lines if line["reason"] == "Check the final hamza"]
    assert hamza == ([3] if code == "ara" and expected[2] != observed[2] else [])
    if code == "ara":
        assert [line["retry"] or line["text"] for line in reviewed_lines] == expected
    assert source.read_bytes() == original
    result.update(id="6" * 32, metadata=known, settings=settings)
    standard = tmp_path / "test.epub"
    epub.build_epub(result, tmp_path, standard)
    outputs = [standard]
    if storage.tool_path("kepubify"):
        outputs.append(tmp_path / "test.kepub.epub")
        epub.build_kepub(standard, outputs[-1])
    for path in outputs:
        with ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            assert ["".join(p.itertext()) for p in root.findall(".//{*}p")] == observed
