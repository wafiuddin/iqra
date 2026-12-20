"""Printed grids beside editable prose. Use this synthetic PDF in the browser too."""
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend.epub import build_epub, build_kepub, validate_epub
from backend.extract import extract_document
from backend.models import BookUpdate, Settings
from backend.storage import tool_path

CELLS = (("Bay", "Count", "Date"), ("Osprey", "37", "May"), ("Wren", "28", "June"))
CAPTION = "Table 1. Nesting survey by month."
TITLE = "Observations from the islands"
SIDES = ("North", "East", "South", "West")


def table_pdf(case="columns", label=CAPTION):
    with fitz.open() as pdf:
        pdf.set_metadata({"title": "Island Journal", "author": "T. Rain"})
        for _ in range(4):
            pdf.new_page(width=520, height=680)
        contents = pdf[0]
        contents.insert_text((40, 65), "Contents", fontsize=20)
        for i, heading in enumerate((TITLE, "Appendix", "Notes")):
            y = 110 + 24 * i
            contents.insert_text((40, y), heading, fontsize=12)
            contents.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(40, y-14, 460, y+5), "page": i+1})
        pdf[2].insert_text((40, 65), "Appendix", fontsize=20)
        pdf[3].insert_text((40, 65), "Notes", fontsize=20)
        pdf.set_toc([[1, "Contents", 1], [1, TITLE, 2], [1, "Appendix", 3], [1, "Notes", 4]])
        page = pdf[1]
        page.insert_text((40, 65), TITLE, fontsize=20)
        for section, y in enumerate((120, 445)):
            for i in range(2 if case in ("ambiguous", "staggered") else 5):
                for column, x in enumerate((40, 280)):
                    if case == "single" and column:
                        continue
                    side = SIDES[2 * section + column]
                    offset = column * 9 if case == "staggered" else 0
                    page.insert_text((x, y + 22 * i + offset), f"{side} birdwatchers saw flight {i+1}.", fontsize=11)
        for x in (40, 190, 335, 480):
            page.draw_line((x, 260), (x, 368), width=1.5)
        for y in (260, 296, 332, 368):
            page.draw_line((40, y), (480, y), width=1.5)
        for r, row in enumerate(CELLS):
            for x, value in zip((50, 200, 345), row):
                if case == "missing" and value == "37":
                    continue
                page.insert_text((x, 282 + 36*r), value)
        page.insert_text((40, 248 if case == "above" else 390), label, fontname="heit", fontsize=10)
        if case == "drawing":
            page.draw_circle((190, 580), 13)
        elif case == "side":
            page.insert_text((485, 300), "Note", fontsize=8)
        elif case == "overlap":
            page.insert_text((100, 262), "Cropped text", fontsize=10)
        elif case == "link":
            page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(45, 264, 130, 288), "page": 2})
        elif case == "rotated":
            page.set_rotation(90)
        return pdf.tobytes()


def convert(path, case="columns", label=CAPTION, **kwargs):
    source = path / "source.pdf"
    original = table_pdf(case, label)
    source.write_bytes(original)
    settings = Settings(cover_page=None, **kwargs).model_dump()
    result = extract_document(str(source), str(path / "assets"), settings)
    assert source.read_bytes() == original
    result["chapters"] = BookUpdate(chapters=result["chapters"]).model_dump(exclude_none=True)["chapters"]
    return dict(result, id=uuid.uuid4().hex, settings=settings)


def middle(book):
    assert [c["source_page"] for c in book["chapters"]] == [1, 2, 3, 4]
    return book["chapters"][1]["blocks"]


def test_table_and_two_column_text_preserve_all_content_in_order(tmp_path):
    book = convert(tmp_path)
    rows = middle(book)
    assert book["stats"]["preserved_pages"] == 0
    assert book["stats"]["images"] == 1
    assert [w["pages"] for w in book["warnings"] if w["code"] == "table_preserved"] == [[2]]
    assert rows[0]["type"] == "heading" and rows[0]["level"] == 1
    assert [b["target_page"] for b in book["chapters"][0]["blocks"] if b["type"] == "toc-entry"] == [2, 3, 4]
    [table] = [b for b in rows if b["type"] == "image"]
    assert table["text"] == CAPTION and table["runs"][0]["italic"]
    assert all(table["alt"].count(cell) == 1 for row in CELLS for cell in row)
    expected = [f"{side} birdwatchers saw flight {i}." for side in SIDES for i in range(1, 6)]
    expected.insert(10, CAPTION)
    assert " ".join(b["text"] for b in rows) == " ".join([TITLE, *expected])
    with fitz.open(tmp_path / "source.pdf") as pdf:
        # Compare the complete crop, including all four frame edges.
        expected = pdf[1].get_pixmap(matrix=fitz.Matrix(3, 3), clip=fitz.Rect(38, 258, 482, 370))
        saved = fitz.Pixmap(str(tmp_path / "assets" / table["src"]))
        assert saved.samples == expected.samples


@pytest.mark.parametrize("case,label", [
    ("above", CAPTION), ("columns", "Jadual 2. Data burung."), ("columns", "Tabel 2. Data burung."),
])
def test_title_above_grid_and_local_labels_survive_once(tmp_path, case, label):
    rows = middle(convert(tmp_path, case, label))
    assert [b["text"] for b in rows if b["type"] == "image"] == [label]
    assert sum(label in b["text"] for b in rows) == 1


def test_single_column_bands_keep_the_grid_between_paragraphs(tmp_path):
    book = convert(tmp_path, "single")
    rows = middle(book)
    text = " ".join(b["text"] for b in rows)
    assert text.index("North") < text.index(CAPTION) < text.index("South")
    assert sum(b["type"] == "image" for b in rows) == 1
    assert not any(w["code"] == "columns" for w in book["warnings"])


@pytest.mark.parametrize("case", ["ambiguous", "staggered", "missing", "drawing", "overlap", "side", "rotated", "link"])
def test_uncertain_layout_retains_full_sheet(tmp_path, case):
    book = convert(tmp_path, case)
    assert book["stats"]["preserved_pages"] == 1
    assert [b.get("src") for b in middle(book)] == ["page-2.jpg"]
    assert not (tmp_path / "assets/table-2.png").exists()
    if case == "link":
        assert any(w["code"] == "links_review" for w in book["warnings"])


@pytest.mark.parametrize("settings", [{"mode": "facsimile"}, {"include_images": False}, {"mode": "reflow"}])
def test_settings_are_respected(tmp_path, settings):
    book = convert(tmp_path, **settings)
    rows = middle(book)
    if settings.get("mode") == "reflow":
        assert all(b["type"] != "image" for b in rows)
        assert any(w["code"] == "complex_reflow" for w in book["warnings"])
    else:
        assert [b.get("src") for b in rows] == ["page-2.jpg"]


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_download_has_one_table_and_working_contents(tmp_path, fmt):
    if fmt == "kepub" and not tool_path("kepubify"):
        pytest.skip("kepubify unavailable")
    book = convert(tmp_path)
    source = path = tmp_path / "book.epub"
    build_epub(book, tmp_path, source)
    if fmt == "kepub":
        path = tmp_path / "book.kepub.epub"
        build_kepub(source, path)
    check = validate_epub(path)
    assert check["status"] == "passed", check
    with ZipFile(path) as archive:
        assert archive.read("EPUB/images/table-2.png") == (tmp_path / "assets/table-2.png").read_bytes()
        root = ET.fromstring(archive.read("EPUB/chapter-2.xhtml"))
        [figure] = root.findall(".//{*}figure")
        [caption] = figure.findall(".//{*}figcaption")
        assert "".join(caption.itertext()) == CAPTION
        assert figure.find(".//{*}img").get("alt") == next(b["alt"] for b in middle(book) if b["type"] == "image")
        content = " ".join("".join(root.find(".//{*}body").itertext()).split())
        assert content.count(CAPTION) == 1
        assert content.count("birdwatchers") == 20
        assert content.index("East") < content.index(CAPTION) < content.index("South")
        contents = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        targets = [a.get("href") for a in contents.findall(".//{*}a")]
        assert "chapter-2.xhtml#page-2" in targets
        assert root.find(".//*[@id='page-2']") is not None
