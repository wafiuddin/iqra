"""Extra printed controls for review-only Arabic and Indonesian decisions."""
from collections import Counter
import os
from time import monotonic
from unittest.mock import patch

from PIL import Image
import pymupdf as fitz
import pytest

from backend import line_review, storage
from test_line_review import row
from test_line_review_matrix import printed_page


@pytest.mark.parametrize("language, saved, alternate, withheld", [
    ("ind", "Ibu datang dari rumah.", "lbu datang dari rumah.", True),
    ("eng+msa+ind", "Kata Iwan kemarin.", "Kata lwan kemarin.", True),
    ("ind", "Ia bekerja dengan Iwan.", "Ia bekerja dengan lwan.", True),
    ("ind", "lbu datang dari rumah.", "Ibu datang dari rumah.", False),
    ("eng", "Ibu datang dari rumah.", "lbu datang dari rumah.", False),
    ("ind", "Ibu datang pukul 11.", "lbu datang pukul 17.", False),
    ("ind", "Pintu IX dibuka.", "Pintu lX dibuka.", False),
])
def test_word_initial_i_disputes_are_reviewed_without_lowercasing(language, saved, alternate, withheld):
    snapshot = [row(saved)], Image.new("L", (480, 620)), [row(alternate)]
    with patch.object(line_review, "_read", return_value=snapshot):
        item, = line_review.compare(None, [dict(id="a", text=saved)], language)["lines"]
    assert item["text"] == saved
    assert item["retry"] == (None if withheld else alternate)
    if withheld:
        assert item["reason"] == "Check similar letters and digits"


ARABIC = [
    "ظهر في الأفق ضوء خافت.",
    "وضعت ليلى دفترها على الكرسي.",
    "التقى أبي بجارنا مصطفى.",
    "تنمو شجرة في فناء المستشفى.",
    "يذهب سامي إلى السوق كل يوم.",
    "تنتظر سلمى قرب باب المقهى.",
    "أرسل عيسى عشر رسائل.",
    "أين أخفيت مفاتيح يحيى؟",
    "جهز عمر فطوره قبل أن يقرأ.",
    "هذا بيت قديم على ضفة النهر.",
    "وصلت هدى إلى بيت جدها.",
    "بقي في الحديقة حتى الغروب.",
    "يستعد البحار للطقس السيئ.",
    "هذا طريق خاطئ إلى المدرسة.",
    "مررنا بمكان هادئ عند الفجر.",
    "سافر القارئ إلى بلاد بعيدة.",
    "يرسم أخي خارطة للموانئ.",
    "نام القط في مكان دافئ.",
    "وجدنا ورقة عند طرف الشاطئ.",
    "أطفأ الرجل ضوء المصباح.",
    "هذا القارئ يعشق الشعر.",
    "لا شيء يمنعنا من السفر.",
    "توجد في المدينة عدة ملاجئ.",
    "أغلقت المدرسة في يوم عاصف.",
]
INDONESIAN = [
    "Ia membeli buku di pasar pagi.",
    "Ia ingin memelihara kucing.",
    "Ia kembali dari stasiun pada sore hari.",
    "Ia tidur di bawah pohon mangga.",
    "Ia memiliki 12 pot bunga di teras.",
    "Ia meminjam pensil milik Iwan.",
    "Ia menyukai pelajaran sejarah.",
    "Ia mengaku belum pernah berlayar.",
    "la adalah nama sebuah nada.",
    "la dibunyikan pada ketukan kedua.",
    "la merupakan nada keenam.",
    "la lebih tinggi daripada sol.",
    "Ibu suka mengunjungi kebun binatang.",
    "Ira berenang di kolam yang dangkal.",
    "Ini jadwal keberangkatan untuk besok.",
    "17 buah sepeda terparkir dengan rapi.",
]

# Held aside during selection of the two narrow crops.
EXTRA = [
    "أعدت هدى حقيبتها للسفر.",
    "توقف عمي عند المقهى.",
    "تبعنا موسى إلى وسط الحي.",
    "عادت سلمى إلى المدرسة.",
    "تبدو الأرض من هنا كالشاطئ.",
    "حضرنا درسا عن المبادئ.",
    "صعد البحار إلى قارب هادئ.",
    "قرأت قصة عن طفل لاجئ.",
    "وصلنا إلى مكان دافئ.",
    "تسكن عمتي قرب الملاجئ.",
    "كتبت 27 صفحة في هذا الدفتر.",
    "قال يحيى إن الطريق آمن.",
]

matrix = pytest.mark.skipif(os.getenv("IQRA_SCAN_MATRIX") != "1", reason="Run with the scan matrices")


def compare_page(page, language, truth, counts):
    start = monotonic()
    snapshot = line_review._read(page, language, False)
    rows, _, alternates = snapshot
    assert len(rows) == len(truth)
    counts["read_ms"] += round((monotonic() - start) * 1000)
    blocks = [dict(id=str(i), text=r["text"]) for i, r in enumerate(rows)]
    with patch.object(line_review, "_read", return_value=snapshot):
        start = monotonic()
        report = line_review.compare(page, blocks, language)
        counts["compare_ms"] += round((monotonic() - start) * 1000)
    assert not report["skipped"]
    for line in report["lines"]:
        index = line["number"] - 1
        expected, text = truth[index], line["text"]
        second = line_review._alternative(rows[index], alternates)
        assert text == blocks[index]["text"]
        counts["lines"] += 1
        if language == "ara":
            if second == text:
                if text == expected:
                    counts["correct"] += 1
                elif any(text == expected[:i] + "ى" + expected[i + 1:]
                         for i, c in enumerate(expected) if c == "ئ"):
                    counts["missing"] += 1
            elif second:
                if text == expected:
                    assert line["retry"] is None and line["reason"]
                    counts["protected"] += 1
                elif second == expected:
                    assert line["retry"] == second
                    counts["retained"] += 1
                else:
                    counts["neither"] += 1
                    counts["neither_withheld"] += int(line["retry"] is None)
            if line["reason"] == "Check the final hamza":
                assert line["retry"] == expected != text == second
                counts["helpful"] += 1
        else:
            if text.startswith("la "):
                assert line["reason"] == "Check similar letters and digits"
                counts["wrong_initial" if expected.startswith("Ia ") else "valid_lowercase"] += 1
            if second and second != text and line["retry"] is None:
                assert line["reason"] == "Check similar letters and digits"
                counts["withheld"] += 1
            if line["retry"] and line["retry"] != text:
                assert line["retry"] == expected != text
                counts["helpful"] += 1


@matrix
def test_hamza_on_additional_original_print(tmp_path):
    total = Counter()
    for cases, size, naskh in [
        (ARABIC, 24, False), (ARABIC, 18, False), (ARABIC, 23, True),
        (EXTRA, 20, False), (EXTRA, 20, True),
    ]:
        counts = Counter()
        for i in range(0, len(cases), 4):
            lines = cases[i:i+4]
            pdf = printed_page(tmp_path, "ara", sentences=lines, size=size, naskh=naskh)
            with fitz.open(pdf) as doc:
                compare_page(doc[0], "ara", lines, counts)
        print("Arabic", size, "Naskh" if naskh else "default", dict(counts))
        total.update(counts)
    assert total["lines"] == 96
    assert total["helpful"] >= total["missing"] / 2


@matrix
@pytest.mark.parametrize("font", ["helv", "tiro"])
def test_capital_i_and_lowercase_l_on_indonesian_print(font):
    language = storage.resolve_ocr_language("auto")
    assert "ind" in language.split("+")
    counts = Counter()
    for size in (19, 14):
        for start in range(0, len(INDONESIAN), 4):
            lines = INDONESIAN[start:start+4]
            with fitz.open() as doc:
                page = doc.new_page(width=620, height=402)
                for i, sentence in enumerate(lines):
                    page.insert_text((52, 84 + i * 70), sentence, fontsize=size, fontname=font)
                pixels = page.get_pixmap(dpi=192, colorspace=fitz.csGRAY)
            with fitz.open() as scan:
                page = scan.new_page(width=620, height=402)
                page.insert_image(page.rect, pixmap=pixels)
                compare_page(page, language, lines, counts)
    print("Indonesian", font, dict(counts))
    assert counts["lines"] == 32
    assert counts["valid_lowercase"] == 8
