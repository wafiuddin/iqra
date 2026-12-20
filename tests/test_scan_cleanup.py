"""New image-only prose, separate from Iqra's samples and normal OCR fixtures."""
from difflib import SequenceMatcher
from itertools import accumulate
import os
from time import monotonic
from unittest.mock import patch

import pymupdf as fitz
import pytest
from PIL import Image

from backend.metadata import _merge_ocr_band, _ocr_lines
from backend.scan_cleanup import recognize_scan
from backend.storage import ocr_directory, resolve_ocr_language


PASSAGES = {
    "eng": [
        "The bakery on Maple Street opened early in winter.",
        "Aida packed warm rolls while Ben swept the steps.",
        "Our little van left at dawn to cross the bridge.",
        "By eight the first train had arrived from Dover.",
        "The baker counted 27 paper bags for the journey.",
        "A small parcel went to the station near the river.",
    ],
    "msa": [
        "Di tepi sungai, Aina menjumpai sehelai kertas.",
        "Dia membuka lipatan itu dengan perlahan.",
        "Sebuah peta lama menunjukkan jalan ke pasar.",
        "Pagi itu kami berjalan ke arah jambatan kecil.",
        "Ada 27 buah basikal berhampiran kedai Rani.",
        "Selepas makan kami pulang ke rumah bersama.",
    ],
    "ind": [
        "Tadi pagi Rina berangkat ke stasiun dengan sepeda.",
        "Ia hendak menjemput pamannya dari kota lain.",
        "Hari ini kereta tiba lebih awal dari biasanya.",
        "Seorang petugas memeriksa 27 tiket perjalanan.",
        "Rina membawa dua gelas teh dan sepotong roti.",
        "Mereka duduk di kursi kayu sambil mengobrol.",
    ],
    "ara": [
        "في المساء عاد عمر إلى البيت مع أخيه.",
        "وقف أحمد عند الباب ينتظر صديقه علي.",
        "حمل الولد كتابه الصغير إلى الحديقة.",
        "في سنة 2024 سافرنا إلى مدينة جديدة.",
        "رسمت مريم صورة جميلة على الورق.",
        "وفي الصباح زرنا السوق مع الأصدقاء.",
    ],
    "jawi": [
        "ساي ممباچ بوکو دالم بيليق ساي.",
        "کامي برچريتا تنتڠ کاون يڠ بايق.",
        "مريک برماءين د تڤي سوڠاي.",
        "ڤد وقتو ڤاݢي کامي ک سکوله.",
        "ساي منوليس سورت کڤد ايبو.",
        "اورڠ ملايو ممباچ توليسن جاوي.",
    ],
}


def scan(document, language, angle=0, faded=False):
    with fitz.open() as original:
        page = original.new_page(width=630, height=523)
        for i, sentence in enumerate(PASSAGES[language]):
            y = 75 + i * 45 + (25 if i >= 3 else 0)
            if language in ("ara", "jawi"):
                tag = "ar" if language == "ara" else "ms-Arab"
                spare, _ = page.insert_htmlbox(
                    fitz.Rect(45, y, 565, y+77), f'<div lang="{tag}" dir="rtl">{sentence}</div>',
                    css="body,div {font-size: 25pt; line-height:1.4; text-align:right;}",
                )
                assert spare >= 0
            else:
                page.insert_text((66, y+28), sentence, fontsize=19, fontname="helv")
        pixels = page.get_pixmap(dpi=200, colorspace=fitz.csGRAY)
        image = Image.frombytes("L", (pixels.width, pixels.height), pixels.samples)
    if angle:
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255,
                             expand=abs(angle) == 90)
    if faded:
        image = image.point(lambda value: 196 + round(value / 5))
    target = document.new_page(width=image.width * 72 / 200, height=image.height * 72 / 200)
    target.insert_image(target.rect, pixmap=fitz.Pixmap(fitz.csGRAY, *image.size, image.tobytes(), False))
    assert target.get_text() == ""
    return target


def test_crop_cannot_duplicate_a_row_or_replace_a_separate_heading():
    title = {"text": "Two Summers", "bbox": (50, 35, 390, 98)}
    intact = {"text": "A tale from the hills", "bbox": (65, 120, 362, 160)}
    clipped = {"text": "A tole fram the hillc", "bbox": (66, 121, 350, 150)}
    side = {"text": "Volume Two", "bbox": (380, 121, 490, 149)}
    assert _merge_ocr_band([intact], [title, clipped, side], 150) == [title, intact, side]


def mock_lines():
    return [
        {"text": text, "size": 18, "bbox": (64, y, 500, y+22)}
        for y, text in zip([87, 132, 177, 247, 292, 337], PASSAGES["eng"])
    ]


def test_clean_recognition_is_never_replaced():
    rows = mock_lines()
    with fitz.open() as doc:
        page = scan(doc, "eng", faded=True)

        def first_only(target, *args):
            assert target is page
            return rows

        assert recognize_scan(page, 0, "eng", None, first_only) is rows


@pytest.mark.parametrize("reason", ["digits", "name", "arabic_mark", "jawi_letter", "uncertain", "failed"])
def test_reject_unsafe_second_pass(reason):
    original = mock_lines()[3:]
    if reason == "arabic_mark":
        original[2].update(text="عاد عُمَر إلى البيت مع أخيه.", _logical=True)
    elif reason == "jawi_letter":
        original[2].update(text=PASSAGES["jawi"][0], _logical=True)
    attempts = []

    def recognize(page, *args):
        attempts.append(page.number)
        if len(attempts) == 1:
            return original
        if reason == "failed":
            raise ValueError("Cannot recognize")
        trial = mock_lines()
        if reason == "uncertain":
            trial[0]["_logical"] = False
        elif reason == "digits":
            trial[4]["text"] = trial[4]["text"].replace("27", "72")
        elif reason == "arabic_mark":
            trial[5].update(text="عاد عمر إلى البيت مع أخيه.", _logical=True)
        elif reason == "jawi_letter":
            trial[5].update(text=PASSAGES["jawi"][0].replace("چ", "ج"), _logical=True)
        else:
            trial[3]["text"] = trial[3]["text"].replace("Dover", "Denver")
        return trial

    with fitz.open() as doc:
        page = scan(doc, "eng", faded=True)
        assert recognize_scan(page, 0, "eng", None, recognize) is original
        assert len(attempts) == 2


def test_failed_reader_cannot_erase_an_earlier_exception_or_invent_text():
    with fitz.open() as doc:
        page = scan(doc, "jawi", faded=True)

        def no_lines(target, *args):
            if target is page:
                raise ValueError("First reader failed")
            return []

        with pytest.raises(ValueError, match="First reader failed"):
            recognize_scan(page, 0, "jawi", None, no_lines)


def test_sideways_fragments_without_a_readable_turn_use_the_image_fallback():
    with fitz.open() as doc:
        page = scan(doc, "eng", -90)
        attempts = []

        def unreadable(target, *args):
            attempts.append(target.rect)
            return [{"text": "? / 3 ~ @", "bbox": (180, 20, 200, 35), "size": 12}]

        assert recognize_scan(page, 0, "eng", None, unreadable) == []
        assert len(attempts) == 3


def test_blank_scan_does_not_trigger_another_engine_pass():
    with fitz.open() as doc:
        page = doc.new_page()

        def blank(target, *args):
            assert target is page
            return []

        assert recognize_scan(page, 0, "eng", None, blank) == []


@pytest.mark.parametrize("code,angle,faded", [
    ("eng", -90, False), ("msa", 0, True), ("ind", 180, False),
    ("ara", -5, False), ("jawi", 90, False),
])
def test_difficult_scans_recover_upright_prose_and_original_boxes(code, angle, faded):
    if not resolve_ocr_language(code):
        pytest.skip(f"Install the local {code} reader")
    with fitz.open() as doc:
        page = scan(doc, code, angle, faded)
        before = page.get_pixmap().samples
        lines = recognize_scan(page, 0, code, ocr_directory(), _ocr_lines)
        assert page.get_pixmap().samples == before
        assert len(lines) == len(PASSAGES[code])
        for observed, expected in zip(lines, PASSAGES[code]):
            # Tesseract can confuse an initial uppercase I with a lowercase l.
            assert SequenceMatcher(None, observed["text"], expected).ratio() >= .97
            assert [c for c in observed["text"] if c.isdigit()] == [c for c in expected if c.isdigit()]
            assert observed.get("_logical", True)
            box = fitz.Rect(observed.get("_source_bbox", observed["bbox"]))
            assert page.rect.contains(box) and not box.is_empty
            if abs(angle) == 90:
                assert box.height > box.width
        assert [l["bbox"][1] for l in lines] == sorted(l["bbox"][1] for l in lines)
        if angle in (90, -90):
            from backend.extract import _scan_has_artwork

            # A physical line on a rotated scan is a column. Check its direction too.
            columns = [line["_source_bbox"][0] for line in lines]
            assert columns == sorted(columns, reverse=angle < 0)
            assert not _scan_has_artwork(page, lines)
            left = 30 if angle < 0 else 402
            page.draw_rect((left, 100, left + 70, 450), fill=(0, 0, 0))
            assert _scan_has_artwork(page, lines)


def _errors(expected, actual):
    """Unicode character edit distance. Count every mark, punctuation sign and space."""
    previous = list(range(len(actual) + 1))
    for i, original in enumerate(expected, 1):
        row = [i]
        for j, observed in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j-1] + (original != observed)))
        previous = row
    return previous[-1]


@pytest.mark.skipif(os.getenv("IQRA_SCAN_MATRIX") != "1", reason="Set IQRA_SCAN_MATRIX=1 for all 25 local scans")
def test_automatic_matrix(tmp_path):
    """Run all five readers on both quarter turns, inversion, skew and faded ink."""
    from backend import metadata
    from backend.extract import extract_document
    from backend.models import Settings

    assert resolve_ocr_language("+".join(PASSAGES)), "Install all five local readers first"
    identity = {"title": "Night at the Fountain", "author": "Anil Setia"}
    settings = Settings(ocr_language="auto", cover_page=None).model_dump()
    for code, sentences in PASSAGES.items():
        expected = " ".join(sentences)
        expected_breaks = set(accumulate(len(s.split()) for s in sentences[:-1]))
        before = after = missing = extra = preserved = 0
        elapsed = 0
        for angle, faded in [(90, False), (-90, False), (180, False), (-5, False), (0, True)]:
            source = tmp_path / f"{code}-{angle}.pdf"
            with fitz.open() as doc:
                scan(doc, code, angle, faded)
                doc.set_metadata(identity)
                doc.save(source)
            attempts = []

            def measure(*args):
                attempts.append([])
                attempts[-1] = _ocr_lines(*args)
                return attempts[-1]

            with patch.object(metadata, "_ocr_lines", measure):
                start = monotonic()
                result = extract_document(str(source), str(source.with_suffix("")), settings,
                                          known_metadata=identity)
                elapsed += monotonic() - start
            assert 1 <= len(attempts) <= 3
            assert "ocr_review" in {w["code"] for w in result["warnings"]}
            blocks = [b for chapter in result["chapters"] for b in chapter["blocks"]]
            paragraphs = [b["text"] for b in blocks if b["type"] == "paragraph"]
            breaks = set(accumulate(len(p.split()) for p in paragraphs[:-1]))
            before += _errors(expected, " ".join(line["text"] for line in attempts[0]))
            after += _errors(expected, " ".join(paragraphs))
            preserved += result["stats"]["preserved_pages"]
            missing += len(expected_breaks - breaks)
            extra += len(breaks - expected_breaks)
        count = len(expected) * 5
        print(f"{code:4} {elapsed:.2f}s  CER {before/count:.2%} -> {after/count:.2%} "
              f"({after}/{count})  paragraph breaks +{extra} -{missing}  images {preserved}")
        assert not preserved and after / count < .02
        assert not extra and not missing
