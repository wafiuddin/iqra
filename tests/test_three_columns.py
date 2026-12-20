"""An off-center third article must never be folded into its neighbor."""
import random

import pymupdf
import pytest

from backend import extract
from test_uneven_columns import TITLE, check_edition


ORIGINS = ((30, 180, 390), (30, 230, 406), (30, 330, 470))
EMPHASIS = {"A02", "B05", "C01"}
TEXT = {"A": "Rain fell on the valley.", "B": "We slept by the canal.", "C": "Terns flew into the bay."}


def triples():
    return [TITLE] + [f"{tag}{i:02} {sentence}" for tag, sentence in TEXT.items() for i in range(9)]


def three_pdf(origins=ORIGINS[0], case="clear"):
    with pymupdf.open() as pdf:
        pdf.set_metadata({"title": TITLE, "author": "Valley Press"})
        page = pdf.new_page(width=612, height=792)
        page.insert_text((30, 68), TITLE, fontsize=18)
        rows = []
        for column, (tag, x) in enumerate(zip(TEXT, origins)):
            for i in range(9):
                text = f"{tag}{i:02} {TEXT[tag]}"
                if column == 1:
                    if case == "sparse" and i > 2:
                        continue
                    if case == "amounts":
                        text = f"{i} / 10"
                    if case == "bridge" and i == 4:
                        text += " The rising tide carried the little boat into the bay."
                y = 120 + 31 * i + (7 * column if case == "stagger" else 0)
                rows.append((x, y, text))
        random.Random(66).shuffle(rows)
        for x, y, text in rows:
            page.insert_text((x, y), text, fontsize=10, fontname="heit" if text[:3] in EMPHASIS else "helv")
        if case == "link":
            page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(30, 110, 140, 123),
                              "uri": "https://example.org/valley"})
        elif case == "rule":
            page.draw_line((166, 94), (166, 390))
        elif case == "sidebar":
            page.insert_text((310, 181), "Source", fontsize=10)
        elif case == "interrupt":
            page.insert_text((30, 261), TITLE, fontsize=14)
        return pdf.tobytes(deflate=True)


@pytest.mark.parametrize("origins,case", [(x, "clear") for x in ORIGINS] + [(ORIGINS[1], "stagger")])
def test_three_distinct_columns_are_read_once_in_order(tmp_path, origins, case):
    source = tmp_path / "three.pdf"
    original = three_pdf(origins, case)
    source.write_bytes(original)
    expected = triples()
    with pymupdf.open(source) as pdf:
        boxes = {"".join(s["text"] for s in row["spans"]): row["bbox"]
                 for block in pdf[0].get_text("dict")["blocks"] for row in block["lines"]}
        assert sorted(boxes) == sorted(expected) and list(boxes) != expected
        for i, tag in enumerate(TEXT):
            lane = [boxes[t] for t in expected if t.startswith(tag) and t[1:3].isdigit()]
            assert len(lane) == 9 and all(abs(b[0] - origins[i]) < 1 for b in lane)
            assert lane == sorted(lane, key=lambda b: b[1])
            if i < 2:
                assert max(b[2] for b in lane) + 12 < origins[i + 1]
    book = check_edition(tmp_path, source, original, expected, EMPHASIS)
    assert len(book["chapters"]) == 1
    assert any(w["code"] == "columns" for w in book["warnings"])


@pytest.mark.parametrize("case", ["sparse", "amounts", "bridge", "interrupt", "sidebar", "rule", "link", "thin"])
def test_unclear_third_lane_prevents_a_partial_two_column_reflow(tmp_path, case):
    source = tmp_path / "uncertain.pdf"
    original = three_pdf((30, 155, 390) if case == "thin" else ORIGINS[0], case)
    source.write_bytes(original)
    check_edition(tmp_path, source, original, [], preserve=True)


def test_a_repeated_line_cannot_hide_an_omission_in_another_column(tmp_path, monkeypatch):
    source = tmp_path / "repeated.pdf"
    original = three_pdf()
    source.write_bytes(original)
    measure = extract.three_columns

    def incorrect_sections(*args):
        sections = measure(*args)
        sections[1][0][0] = sections[2][0][0]
        return sections

    monkeypatch.setattr(extract, "three_columns", incorrect_sections)
    check_edition(tmp_path, source, original, [], preserve=True)
