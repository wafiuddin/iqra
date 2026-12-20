"""Only strong independent support can withhold a disputed Arabic reading."""
from collections import Counter
from unittest.mock import patch

import pymupdf as fitz
import pytest
from PIL import Image

from backend import line_review, rtl_ocr
from test_line_review_controls import compare_page, matrix
from test_line_review_hamza import arabic
from test_line_review_matrix import PASSAGES, printed_page
from test_scan_cleanup import scan

SAVED = "حضر أحمد في المساء."
OTHER = "حضر احمد في المساء."


@pytest.mark.parametrize("variants, withhold", [
    ([(SAVED, .81), (SAVED, .8), ("", .20)], True),
    ([(SAVED, .8), (SAVED, .8), (OTHER, .1)], False),
    ([(SAVED, .99), (SAVED, .99)], False),
    ([(SAVED, .69), ("قصد أحمد في المساء.", .8), ("حضر أحمد في الصباح.", .8)], False),
    ([(SAVED, .70), ("قصد أحمد في المساء.", .8), ("حضر أحمد في الصباح.", .8)], True),
    ([(SAVED, .99), ("حضر احمد في الصباح.", .9), ("حضر أحمد في الصباح.", .8)], False),
    ([(SAVED, .99), ("حضر أحمد في وقت مبكر.", .9), ("حضر أحمد في الصباح.", .8)], False),
    ([(SAVED, .99), ("حضر أحمد في الليل.", .9), ("حضر أحمد في الصباح.", float("nan"))], False),
])
def test_withhold_only_with_consistent_support(variants, withhold):
    assert line_review._supports_saved(SAVED, OTHER, variants) is withhold


@pytest.mark.parametrize("before, after", [
    ("أحمد قرأ 16 صفحة.", "أحمد قرأ 18 صفحة."),
    ("مع أحمَد في القرية.", "مع أحمد في القرية."),
    ("مع أحمَد في القرية.", "مع أحَمد في القرية."),
    ("في شارع آخر.", "في شارع آخر؟"),
    ("مررنا بالميناء قبل العشاء.", "مررنا بالمدينة بعد العشاء."),
    ("هذا هو الشاطى.", "هذا هو الشاطئ."),
    ("مع ڤد أحمد في البيت.", "مع ڤد احمد في البيت."),
    ("مع أحمد في البيت.", "مع اڤمد في البيت."),
])
def test_other_scripts_digits_marks_and_additions_are_outside_vote(before, after):
    original, other = arabic(before), arabic(after)
    for enabled, code, trusted in [(True, "ara", True), (False, "ara", True), (True, "jawi", True),
                                   (True, "ara", False)]:
        rows = [dict(original, _rtl_model=code, _logical=trusted)], Image.new("L", (480, 620)), [other]
        with patch.object(line_review, "_read", return_value=rows), patch.object(rtl_ocr, "review_crops") as read:
            line_review.compare(None, [dict(id="a", text=before)], "ara+jawi", check_hamza=enabled)
            read.assert_not_called()


def test_real_disagreement_requires_trusted_arabic_script():
    initial, second = arabic(SAVED), arabic(OTHER)
    for before, after, enabled in [
        (initial, second, False),
        (dict(initial, _rtl_model="jawi"), second, True),
        (initial, dict(second, _rtl_model="jawi"), True),
        (dict(initial, _logical=False), second, True),
        (initial, dict(second, _logical=False), True),
    ]:
        rows = [before], Image.new("L", (480, 620)), [after]
        with patch.object(line_review, "_read", return_value=rows), patch.object(rtl_ocr, "review_crops") as read:
            line_review.compare(None, [dict(id="a", text=SAVED)], "ara+jawi", check_hamza=enabled)
            read.assert_not_called()


def test_disputes_do_not_displace_matching_lines_or_lose_proposals_on_timeout(monkeypatch):
    # Distinct full-word labels prevent neighboring rows from matching the same crop.
    texts = [f"{SAVED if i < 8 else 'على الشاطى'} {chr(0x621 + i) * 5}" for i in range(22)]
    rows = [dict(arabic(text, 40 * i), height=920) for i, text in enumerate(texts)]
    alternatives = [dict(r, text=r["text"].replace("أحمد", "احمد")) for r in rows]
    blocks = [dict(id=str(i), text=r["text"]) for i, r in enumerate(rows)]
    monkeypatch.setattr(line_review, "_read", lambda *args: (rows, Image.new("L", (480, 920)), alternatives))
    calls = []

    def timeout(pixels, languages, directory, *, boxes):
        calls.append(boxes)
        raise TimeoutError()

    monkeypatch.setattr(rtl_ocr, "_read", timeout)
    result = line_review.compare(None, blocks, "ara")
    assert calls == [[row["_review_crop"][1] for row in rows[8:20] + rows[:6]]]
    assert [item["retry"] for item in result["lines"]] == [r["text"] for r in alternatives]


PRINT = [
    "سكنت سلمى في شارع قديم.",
    "رأيت اسما طويلا على الحائط.",
    "نبحث عن المأوى قبل حلول الليل.",
    "بنى الجار سورا حول بيته.",
    "سعى أحمد إلى إصلاح الباب.",
    "لا ننسى هدية عيد الأضحى.",
    "أمي لا تخشى من المطر.",
    "كان هذا منتهى طموحه.",
    "رسمت ليلى قلبا على الدفتر.",
    "جاء ابني إلى الحديقة مبكرا.",
    "استيقظ سامر وقت الفجر.",
    "اكتب العنوان هنا من فضلك.",
    "ابنة الجيران تحب الفن.",
    "اذهب إلى المتجر يا يوسف.",
    "انطلق القطار عند الفجر.",
    "اشتريت قلما جديدا أمس.",
    "ابتعد خالد عن الطريق.",
    "انتظرنا الحافلة نصف ساعة.",
    "نظرت إلى مكان هادئ وراء النهر.",
    "رافقني صديقي إلى الشاطئ.",
    "لا تغادر الميناء بعد الغروب.",
    "أكمل القراءة قبل العشاء.",
    "أعد صالح فنجان الشاي.",
    "مررنا بخمسة موانئ في شهر.",
    "تسكن هند في حي هادئ.",
    "إن الجو جميل في هذا الصباح.",
    "ما أروع صفاء هذا الماء.",
    "أبي يعمل في مستشفى صغير.",
    "استعدوا للسفر في يوم دافئ.",
    "غادرت الأسرة بيتها الهادئ.",
    "التقى الطلاب بقارئ مشهور.",
    "لا تتوقف عن القراءة يا صديقي.",
]


@matrix
def test_supplemental_arabic_print(tmp_path):
    totals = Counter()
    for size, naskh in [(22, False), (16, False), (21, True), (19, True)]:
        counts = Counter()
        for i in range(0, len(PRINT), 4):
            sentences = PRINT[i:i + 4]
            pdf = printed_page(tmp_path, "ara", sentences=sentences, size=size, naskh=naskh)
            with fitz.open(pdf) as doc:
                compare_page(doc[0], "ara", sentences, counts)
        print("Disputes", size, "Naskh" if naskh else "default", dict(counts))
        totals.update(counts)
    assert totals["lines"] == 128


@matrix
def test_explicit_jawi_pages_never_use_arabic_crops(tmp_path):
    def check(page, expected):
        blocks = [dict(id=str(i), text=text) for i, text in enumerate(expected)]
        with patch.object(rtl_ocr, "review_crops") as read:
            result = line_review.compare(page, blocks, "jawi")
            read.assert_not_called()
        ordered = sorted(result["lines"], key=lambda item: item["number"])
        assert [line["text"] for line in ordered] == expected
        assert all(line["retry"] in (None, line["text"]) for line in ordered)

    from test_scan_cleanup import PASSAGES as difficult
    for angle in (90, -90, 180, -5, 0):
        with fitz.open() as doc:
            check(scan(doc, "jawi", angle, faded=angle == 0), difficult["jawi"])
    with fitz.open(printed_page(tmp_path, "jawi")) as doc:
        check(doc[0], PASSAGES["jawi"])
