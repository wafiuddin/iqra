"""A second opinion on word-final hamza is optional and review-only."""
from collections import Counter
import os
from time import monotonic
from unittest.mock import patch

import pymupdf as fitz
import pytest
from PIL import Image

from backend import line_review, rtl_ocr, rtl_worker
from test_line_review import row
from test_line_review_matrix import printed_page
from test_scan_cleanup import PASSAGES, scan

SAVED = "على الشاطى 12."
CORRECT = "على الشاطئ 12."


def test_variants_use_one_read_only_crop_and_three_bounded_sizes():
    image = Image.new("L", (300, 300), 0)
    original = image.tobytes()
    groups = rtl_worker.review_crops(image, [(25, 10, 225, 110)], lambda clip: clip.size)
    assert groups == {"lines": [[(100, 60), (84, 60), (64, 52)]]}
    assert image.tobytes() == original


@pytest.mark.parametrize("alternate, score, offered", [
    (CORRECT, .80, True),
    (CORRECT, .79, False),
    (CORRECT, float("nan"), False),
    ("على الشاطئ 13.", .96, False),
    ("على الشاطئ 12", .96, False),
    ("على الشَاطئ 12.", .96, False),
    ("على الشاطىئ 12.", .96, False),
    ("علئ الشاطئ 12.", .96, False),
    ("على الشاطي 12.", .96, False),
])
def test_accept_only_one_final_hamza_change(monkeypatch, alternate, score, offered):
    line = dict(text=SAVED, retry=SAVED, reason="")
    monkeypatch.setattr(rtl_ocr, "review_crops", lambda *args: [[(alternate, score)]])
    line_review._check_arabic([(line, None)])
    assert line == dict(text=SAVED, retry=CORRECT if offered else SAVED,
                        reason="Check the final hamza" if offered else "")


@pytest.mark.parametrize("last, offered", [
    (SAVED, True),
    (CORRECT, True),
    ("علئ الشاطى 12.", False),  # Two different eligible words. Do not pick one.
])
def test_competing_hamzas_are_never_combined_or_ranked(monkeypatch, last, offered):
    line = dict(text=SAVED, retry=SAVED, reason="")
    monkeypatch.setattr(rtl_ocr, "review_crops", lambda *args: [[(SAVED, .99), (CORRECT, .80), (last, .95)]])
    line_review._check_arabic([(line, None)])
    assert line == dict(text=SAVED, retry=CORRECT if offered else SAVED,
                        reason="Check the final hamza" if offered else "")


def arabic(text, top=60):
    return dict(row(text, top), _rtl_model="ara", _review_crop=(b"png", (1, top, 5, top + 26)))


def test_skip_other_scripts_unmatched_lines_and_existing_differences(monkeypatch):
    def unexpected(*args):
        pytest.fail("No third pass is warranted")

    monkeypatch.setattr(rtl_ocr, "review_crops", unexpected)
    for initial, alternate, enabled in [
        (arabic(SAVED), arabic(SAVED), False),
        (arabic(SAVED), arabic(CORRECT), True),
        (dict(arabic(SAVED), _rtl_model="jawi"), arabic(SAVED), True),
        (arabic(SAVED), dict(arabic(SAVED), _rtl_model="jawi"), True),
        (dict(arabic(SAVED), _logical=False), arabic(SAVED), True),
        (arabic(SAVED), dict(arabic(SAVED), _logical=False), True),
        (arabic(SAVED), arabic(SAVED, 200), True),
        (arabic("ڤد الشاطى"), arabic("ڤد الشاطى"), True),
        (arabic("ساروا إلىه"), arabic("ساروا إلىه"), True),
        (arabic("قرب الشاطىَ"), arabic("قرب الشاطىَ"), True),
    ]:
        rows = [initial], Image.new("L", (480, 620)), [alternate]
        with patch.object(line_review, "_read", return_value=rows):
            blocks = [dict(id="b", text=initial["text"])]
            line_review.compare(None, blocks, "ara+jawi", check_hamza=enabled)


def test_bounded_single_request_and_optional_worker_failure(monkeypatch):
    rows = [arabic(f"على الشاطى {n}.", n * 40) for n in range(15)]
    blocks = [dict(id=str(i), text=r["text"]) for i, r in enumerate(rows)]
    monkeypatch.setattr(line_review, "_read", lambda *args: (rows, Image.new("L", (480, 620)), rows))
    calls = []

    def timeout(pixels, languages, directory, *, boxes):
        assert pixels == b"png" and languages == ["ara"]
        calls.append(boxes)
        raise TimeoutError()

    monkeypatch.setattr(rtl_ocr, "_read", timeout)
    lines = line_review.compare(None, blocks, "ara")["lines"]
    assert calls == [[r["_review_crop"][1] for r in rows[:12]]]
    assert len(lines) == 15 and all(not line["reason"] and line["retry"] == line["text"] for line in lines)


def test_only_review_can_retain_an_arabic_raster(monkeypatch, tmp_path):
    result = dict(lines=[((0, 0, 5, 12), SAVED)], code="ara", uncertain=False)
    monkeypatch.setattr(rtl_ocr, "_read", lambda *args: result)
    with fitz.open() as doc:
        page = doc.new_page()
        assert "_review_crop" not in rtl_ocr.recognize(page, ["ara"], tmp_path)[0]
        assert "_review_crop" in rtl_ocr.recognize(page, ["ara"], tmp_path, retain_arabic=True)[0]
        result.update(code="jawi")
        assert "_review_crop" not in rtl_ocr.recognize(page, ["jawi"], tmp_path, retain_arabic=True)[0]


# Independent controls include real alif maqsura endings, hamza in different
# positions, two-digit numbers and unrelated punctuation.
SENTENCES = [
    "زرنا سوق القرية مع سلمى.",
    "انتظر أبي الحافلة مع موسى.",
    "أغلق المدير باب المستشفى.",
    "بقي هنا حتى وصل عيسى.",
    "وجدت كتابي قرب المقهى.",
    "عاد خالد ماشيا إلى المرسى.",
    "علقت لوحة على المبنى.",
    "صنع أخي قطعة من الحلوى.",
    "استمع الطفل إلى القارئ.",
    "عاد المركب قبل أن يحل المساء.",
    "هذا دفتر خاص بالمبتدئ.",
    "وصل الطبيب إلى غرفة الطوارئ.",
    "كانت تحب البحر الهادئ.",
    "يبحث العامل عن مكان دافئ.",
    "أرسل رئيس النادي رسالة تهنئة.",
    "ذهبت مع عمي إلى أحد الموانئ.",
    "تفتح المكتبة أبوابها لكل قارئ.",
    "أمسك الحارس بمفتاح المخابئ.",
    "هذا يحدث في كل فصل شتاء.",
    "أختي تحب الرسم على الشواطئ.",
    "الوقت مناسب لتعلم المبادئ.",
    "جاءني خبر مفاجئ.",
    "السفر عبر البحر متعب.",
    "هذا الختم الأزرق خاطئ.",
    "أين وضع القارئ كتابه الجديد؟",
    "صوت هادئ يصل من النافذة.",
    "وصلنا إلى شاطئ بعيد بعد الظهر.",
    "انتظرت 25 دقيقة في المقهى.",
    "الأيام تمضي بسرعة كبيرة.",
    "لم يغادر علي حتى المساء.",
    "مرت 20 ساعة على الرحلة.",
    "رأينا طفلا يحمل هدية صغيرة.",
]


@pytest.mark.skipif(os.getenv("IQRA_SCAN_MATRIX") != "1", reason="Run with the scan matrices")
def test_final_hamza_across_type_sizes_and_cleanup(tmp_path, monkeypatch):
    totals = Counter()
    read = rtl_ocr.review_crops

    def timed(crops, directory):
        start = monotonic()
        result = read(crops, directory)
        totals.update(requests=1, crops=len(crops), milliseconds=round(1000 * (monotonic() - start)))
        return result

    monkeypatch.setattr(rtl_ocr, "review_crops", timed)

    def measure(page, expected):
        snapshot = line_review._read(page, "ara", False)
        assert len(snapshot[0]) == len(expected)
        blocks = [dict(id=str(i), text=r["text"]) for i, r in enumerate(snapshot[0])]
        with patch.object(line_review, "_read", return_value=snapshot):
            before = line_review.compare(page, blocks, "ara", check_hamza=False)
            after = line_review.compare(page, blocks, "ara")
        assert before["skipped"] == after["skipped"] == 0
        initial = {line["number"]: line for line in before["lines"]}
        for line in after["lines"]:
            saved = initial[line["number"]]
            truth = expected[line["number"] - 1]
            totals["lines"] += 1
            if saved["retry"] == saved["text"]:
                totals["agreed"] += 1
                if saved["text"] == truth:
                    totals["already_correct"] += 1
                elif any(saved["text"] == truth[:i] + "ى" + truth[i + 1:]
                         for i, c in enumerate(truth) if c == "ئ"):
                    totals["missing_hamza"] += 1
                else:
                    totals["other_errors"] += 1
            elif saved["retry"]:
                if saved["text"] == truth:
                    assert line == dict(saved, retry=None)
                    totals["protected"] += 1
                elif saved["retry"] == truth:
                    assert line == saved
                    totals["retained"] += 1
            if saved != line:
                if line["retry"] is None:
                    assert saved["retry"] and saved["retry"] != saved["text"]
                    assert saved["retry"] != truth and line == dict(saved, retry=None)
                    totals["withheld"] += 1
                    continue
                assert saved["retry"] == saved["text"]
                assert line == dict(saved, retry=truth, reason="Check the final hamza")
                assert saved["text"] != truth
                totals["helpful"] += 1

    for size in (24, 18, 23):
        for start in range(0, len(SENTENCES), 4):
            sentences = SENTENCES[start:start + 4]
            source = printed_page(tmp_path, "ara", sentences=sentences, size=size, naskh=size == 23)
            with fitz.open(source) as doc:
                measure(doc[0], sentences)
    for angle in (90, -90, 180, -5, 0):
        with fitz.open() as doc:
            measure(scan(doc, "ara", angle, faded=angle == 0), PASSAGES["ara"])
    print("Arabic review", dict(totals))
    assert totals["lines"] == 126
    assert totals["helpful"] >= totals["missing_hamza"] * 2 / 3
