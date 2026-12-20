"""The lead and sign-off belong to the sheet, not to either of the two articles."""
import pymupdf
import pytest

from test_uneven_columns import ITALIC, LOCAL, TITLE, check_edition, lanes, newspaper_pdf, reading_order


LEAD = "Our two river captains set out from the same harbour but took different routes to the lighthouse."
CLOSE = "Both boats were safely moored by sunset, and the keeper of the harbour went home to his family."
EDGE_ITALIC = ITALIC | {CLOSE[:3]}


def edge_pdf(x=372, case="both"):
    original = newspaper_pdf(x, "short" if case in ("both", "local") else "none")
    with pymupdf.open(stream=original, filetype="pdf") as pdf:
        page = pdf[0]
        # The drawing order is deliberately different from the reading order.
        if case in ("both", "closing"):
            page.insert_text((40, 660), CLOSE, fontname="heit", fontsize=10)
        if case in ("both", "opening", "sidebar", "tall", "link"):
            page.insert_text((40, 98), LEAD, fontsize=10)
        if case in ("interruption", "touching"):
            page.insert_text((40, 364 if case == "interruption" else 110), LEAD, fontsize=10)
        if case == "sidebar":
            page.insert_text((554, 278), "Side", fontsize=10)
        if case == "tall":
            page.insert_text((x, 104), "Day one", fontsize=10)
        if case == "link":
            page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40, 87, 91, 100),
                              "uri": "https://example.org/ferries"})
        return pdf.tobytes(deflate=True)


def expected_order(x=372, case="both"):
    rows = reading_order(x, "short" if case in ("local", "both") else "none")
    if case in ("both", "opening"):
        rows.insert(1, LEAD)
    if case in ("both", "closing"):
        rows.append(CLOSE)
    return rows


@pytest.mark.parametrize("x", [267, 325, 372])
@pytest.mark.parametrize("case", ["opening", "closing", "both", "local"])
def test_articles_keep_their_order_between_shared_paragraphs(tmp_path, x, case):
    source = tmp_path / "edges.pdf"
    original = edge_pdf(x, case)
    source.write_bytes(original)
    expected = expected_order(x, case)
    left, right = lanes(x)
    with pymupdf.open(source) as doc:
        boxes = {"".join(s["text"] for s in row["spans"]): row["bbox"]
                 for block in doc[0].get_text("dict")["blocks"] for row in block["lines"]}
        assert sorted(boxes) == sorted(expected) and list(boxes) != expected
        if LEAD in boxes:
            assert boxes[LEAD][2] > x and boxes[LEAD][3] < min(boxes[col[0]][1] for col in (left, right))
        if CLOSE in boxes:
            assert boxes[CLOSE][2] > x and boxes[CLOSE][1] > max(boxes[col[-1]][3] for col in (left, right))
    book = check_edition(tmp_path, source, original, expected, EDGE_ITALIC)
    chapter, = book["chapters"]
    assert chapter["title"] == TITLE
    if LOCAL in expected:
        subhead = chapter["blocks"][expected.index(LOCAL)]
        assert subhead["type"] == "heading" and subhead["level"] == 2
    assert any(w["code"] == "columns" for w in book["warnings"])


@pytest.mark.parametrize("case", ["interruption", "touching", "sidebar", "tall", "link"])
def test_uncertain_crossings_and_other_material_keep_the_sheet(tmp_path, case):
    source = tmp_path / "edges.pdf"
    original = edge_pdf(267, case)
    source.write_bytes(original)
    check_edition(tmp_path, source, original, [], preserve=True)


def test_explicit_chapter_inside_the_article_keeps_its_own_heading(tmp_path):
    source = tmp_path / "chapters.pdf"
    with pymupdf.open(stream=newspaper_pdf(), filetype="pdf") as pdf:
        pdf[0].insert_text((40, 390), "Chapter 2", fontsize=18)
        original = pdf.tobytes()
    source.write_bytes(original)
    expected = reading_order(267, "short")
    expected[expected.index(LOCAL)] = "Chapter 2"
    book = check_edition(tmp_path, source, original, expected)
    assert [c["title"] for c in book["chapters"]] == [TITLE, "Chapter 2"]
