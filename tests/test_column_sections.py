"""Two column pairs interrupted by one wide heading, with different margins."""
from io import BytesIO
import random

import pymupdf
from PIL import Image
import pytest

from test_uneven_columns import check_edition, newspaper_pdf


OPENING = "AN ACCOUNT OF THE VALLEY BELOW THE PINES"
DIVIDER = "THE LONG JOURNEY HOME ACROSS THE MOUNTAIN"
LOCAL = "After the Rain"
EMPHASIS = {"A02", "B04", "C06", "D01"}
STORIES = {
    "A": "Mira crossed the river with a lantern.",
    "B": "We followed a tiny firefly through the damp old forest.",
    "C": "The children returned just before the first light appeared.",
    "D": "The sun rose above the hill.",
}


def valley_pdf(case="clear"):
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=624, height=830)
        pdf.set_metadata({"title": OPENING, "author": "Valley News"})
        page.insert_text((48, 64), OPENING, fontsize=18)
        page.insert_text((73, 416 if case == "crowded" else 375), DIVIDER, fontsize=13 if case == "gutter" else 18)
        page.insert_text((48, 209), LOCAL, fontsize=14)
        rows = []
        for lane, x in zip(STORIES, (48, 270, 73, 450 if case == "gutter" else 386)):
            for i in range(6):
                if lane == "C" and i > 3 and case == "sparse":
                    continue
                y = (110 if lane in "AB" else 438) + i * 39
                rows.append((x, y, f"{lane}{i+1:02} {STORIES[lane]}"))
        random.Random(615).shuffle(rows)
        for x, y, text in rows:
            page.insert_text((x, y), text, fontname="heit" if text[:3] in EMPHASIS else "helv", fontsize=10)
        if case == "sidebar":
            page.insert_text((531, 578), "See map", fontsize=10)
        elif case == "bridge":
            page.insert_text((141, 498), "A body line spanning both columns disrupts the printed order of this article.", fontsize=10)
        elif case == "overlap":
            page.insert_text((551, 375), "Extra", fontsize=10)
        elif case == "direction":
            page.insert_text((600, 602), "Side text", fontsize=10, rotate=90)
        elif case == "link":
            page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(48, 95, 128, 112),
                              "uri": "https://example.org/article"})
        elif case == "picture":
            graphic = BytesIO()
            Image.new("RGB", (40, 40), "teal").save(graphic, "PNG")
            page.insert_image((551, 537, 591, 577), stream=graphic.getvalue())
        elif case == "table":
            for x in (73, 167, 261):
                page.draw_line((x, 680), (x, 752))
            for y in (680, 716, 752):
                page.draw_line((73, y), (261, y))
        return pdf.tobytes(deflate=True)


def valley_order():
    rows = [f"{lane}{i:02} {text}" for lane, text in STORIES.items() for i in range(1, 7)]
    return [OPENING, *rows[:3], LOCAL, *rows[3:12], DIVIDER, *rows[12:]]


@pytest.mark.parametrize("mode", ["auto", "reflow"])
def test_different_margins_above_and_below_heading(tmp_path, mode):
    source = tmp_path / "valley.pdf"
    original = valley_pdf()
    source.write_bytes(original)
    expected = valley_order()
    with pymupdf.open(source) as pdf:
        boxes = {"".join(s["text"] for s in row["spans"]): row["bbox"]
                 for block in pdf[0].get_text("dict")["blocks"] for row in block["lines"]}
        assert sorted(boxes) == sorted(expected) and list(boxes) != expected
        a, b, c, d = [boxes[f"{lane}01 {text}"] for lane, text in STORIES.items()]
        assert a[2] < b[0] < 312 < c[2] < d[0]
        assert boxes[DIVIDER][0] < a[2] and boxes[DIVIDER][2] > d[0]
    book = check_edition(tmp_path, source, original, expected, EMPHASIS, mode=mode)
    chapter, = book["chapters"]
    assert [b["text"] for b in chapter["blocks"] if b["type"] == "heading"] == [OPENING, LOCAL, DIVIDER]
    assert any(w["code"] == "columns" for w in book["warnings"])
    assert not any(w["code"] == "complex_reflow" for w in book["warnings"])


@pytest.mark.parametrize("case", ["crowded", "overlap", "sidebar", "bridge", "sparse", "link", "gutter",
                                  "picture", "direction", "table", "facsimile"])
def test_unclear_sections_stay_whole_in_both_formats(tmp_path, case):
    source = tmp_path / "valley.pdf"
    original = valley_pdf(case)
    source.write_bytes(original)
    book = check_edition(tmp_path, source, original, [], preserve=True,
                         mode="facsimile" if case == "facsimile" else "auto")
    if case == "link":
        assert any(w["code"] == "links_review" for w in book["warnings"])


def test_broad_body_line_still_requires_preservation(tmp_path):
    original = newspaper_pdf(267, "crossing")
    with pymupdf.open(stream=original, filetype="pdf") as pdf:
        pdf[0].insert_text((155, 466), "Half of the full row belongs to the other story.", fontsize=10)
        original = pdf.tobytes()
    source = tmp_path / "newspaper.pdf"
    source.write_bytes(original)
    check_edition(tmp_path, source, original, [], preserve=True)
