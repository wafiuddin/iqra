"""One printing rule must not interleave two independent newspaper articles."""
import pymupdf
import pytest

import test_uneven_columns
from test_uneven_columns import TITLE, check_edition, check_source, lanes, newspaper_pdf, reading_order


def ruled_pdf(x=267, case="gutter"):
    original = newspaper_pdf(x)
    gutter = {267: 247, 325: 278, 372: 349}[x]
    with pymupdf.open(stream=original, filetype="pdf") as pdf:
        page = pdf[0]
        if case == "title":
            page.draw_line((555, 91), (40, 91), width=1)
        elif case == "interior":
            page.draw_line((40, 360), (555, 360), width=.5)
        elif case == "underline":
            page.draw_line((80, 91), (176, 91), width=.5)
        elif case == "box":
            page.draw_rect((gutter - .5, 103, gutter + .5, 613))
        elif case == "diagram":
            page.draw_polyline([(gutter, 103), (gutter - 4, 415), (gutter, 613)])
        else:
            start = (167 if case == "crossing" else gutter, 103)
            end = (start[0], 251 if case == "stub" else 613)
            page.draw_line(end, start, width=4 if case == "thick" else .5)
            if case == "link":
                page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40, 114, 116, 126),
                                  "uri": "https://example.org/ferries"})
            elif case == "extra":
                page.draw_line((40, 297), (555, 297), width=.5)
            elif case == "table":
                for y in (100, 135, 170):
                    page.draw_line((40, y), (555, y), width=.5)
                for edge in (40, 555):
                    page.draw_line((edge, 100), (edge, 170), width=.5)
            elif case == "labels":
                page.insert_text((40, 98), "Place", fontsize=10)
                page.insert_text((x, 98), "Description", fontsize=10)
        return pdf.tobytes(deflate=True)


@pytest.mark.parametrize("x", [267, 325, 372])
@pytest.mark.parametrize("case", ["gutter", "title"])
def test_single_rule_keeps_each_article_together(tmp_path, x, case):
    source = tmp_path / "newspaper.pdf"
    original = ruled_pdf(x, case)
    source.write_bytes(original)
    expected = reading_order(x, "none")
    check_source(source, x, expected)
    with pymupdf.open(source) as pdf:
        rule, = pdf[0].get_drawings()
        boxes = {"".join(s["text"] for s in row["spans"]): row["bbox"]
                 for block in pdf[0].get_text("dict")["blocks"] for row in block["lines"]}
        left, right = lanes(x)
        if case == "gutter":
            assert max(boxes[t][2] for t in left) < rule["rect"].x0 < min(boxes[t][0] for t in right)
        else:
            assert boxes[TITLE][3] < rule["rect"].y0 < min(boxes[t][1] for t in left + right)
    book = check_edition(tmp_path, source, original, expected)
    assert any(w["code"] == "columns" for w in book["warnings"])
    assert len(book["chapters"]) == 1


@pytest.mark.parametrize("case", ["interior", "underline", "stub", "thick", "box", "diagram", "crossing",
                                  "extra", "labels", "table", "link", "facsimile"])
def test_other_graphics_and_table_evidence_preserve_both_articles(tmp_path, case):
    source = tmp_path / "uncertain.pdf"
    original = ruled_pdf(267, case)
    source.write_bytes(original)
    check_edition(tmp_path, source, original, [], preserve=True,
                  mode="facsimile" if case == "facsimile" else "auto")


@pytest.mark.parametrize("label", ["Jadual 3", "Figure IV"])
def test_numbered_caption_is_not_a_newspaper_title(tmp_path, monkeypatch, label):
    monkeypatch.setattr(test_uneven_columns, "TITLE", f"{label}. Coastal routes, departures and destinations")
    source = tmp_path / "caption.pdf"
    original = ruled_pdf(267, "title")
    source.write_bytes(original)
    check_edition(tmp_path, source, original, [], preserve=True)
