"""Generated native PDFs with upright displayed text and a rotated writing plane."""
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Chapter, Settings
from backend.storage import tool_path
from test_illustrated_editions import compare_sheet


PARAGRAPHS = [
    "Mira wrote down the hour of our departure.",
    "Bea handed me her pocket compass.",
    "Ravi saw a lighthouse through the mist.",
    "John watched the birds above the bay.",
    "Jane steered us past a small fishing boat.",
    "Amira waved to the children on the shore.",
]


def rotated_pdf(angle, *, cropped=False, case="clean"):
    # A viewer applies /Rotate after the PDF text operators. By contrast, a
    # metadata-only rotation leaves the original writing plane horizontal.
    physical = 0 if case == "metadata" else angle
    width, height = (648, 432) if physical in (90, 270) else (432, 648)
    extra = 120 if cropped else 0
    with fitz.open() as doc:
        page = doc.new_page(width=width + extra, height=height + extra)
        if cropped:
            page.set_cropbox(fitz.Rect(50, 45, width + 50, height + 45))
        page.set_rotation(physical)
        to_pdf = page.derotation_matrix
        page.set_rotation(0)
        # Neither the object stream nor its reverse is the visual reading order.
        for i in (1, 3, 5, 4, 2, 0):
            point = fitz.Point(40, 70 + i * 97) * to_pdf
            page.insert_text(point, PARAGRAPHS[i], fontsize=11, rotate=physical,
                             fontname="heit" if i == 2 else "helv")
        box = fitz.Rect(145, 95, 276, 140) * to_pdf
        if case == "vector":
            page.draw_rect(box, fill=(0, 0, 1))
        elif case == "bitmap":
            image = fitz.Pixmap(fitz.csRGB, (0, 0, 180, 120), False)
            image.clear_with(105)
            page.insert_image(box, pixmap=image)
        elif case in ("link", "link-folio"):
            page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(40, 53, 225, 78) * to_pdf,
                              "uri": "https://example.invalid/journal"})
            if case == "link-folio":
                page.insert_text(fitz.Point(40, 18) * to_pdf, "1", fontsize=8, rotate=physical)
        elif case == "annotation":
            page.add_rect_annot(box)
        elif case == "widget":
            field = fitz.Widget()
            field.field_type = fitz.PDF_WIDGET_TYPE_TEXT
            field.field_name = "journal"
            field.rect = box
            page.add_widget(field)
        elif case == "mixed":
            page.insert_text((175, 175), "A sideways note.", fontsize=12)
        page.set_rotation(angle)
        return doc.tobytes()


def convert(root, angle, *, case="clean", cropped=False, mode="auto"):
    data = rotated_pdf(angle, cropped=cropped, case=case)
    source = root / "source.pdf"
    source.write_bytes(data)
    settings = Settings(mode=mode, cover_page=None).model_dump()
    result = extract_document(str(source), str(root / "assets"), settings)
    assert source.read_bytes() == data
    with fitz.open(source) as doc:
        assert set(PARAGRAPHS) <= set(doc[0].get_text().splitlines())
    return dict(result, id=uuid.uuid4().hex, settings=settings)


def assert_prose(book):
    chapter, = book["chapters"]
    Chapter.model_validate(chapter)
    blocks = chapter["blocks"]
    assert [(b["type"], b["text"]) for b in blocks] == [("paragraph", text) for text in PARAGRAPHS]
    assert all("".join(r["text"] for r in b["runs"]) == b["text"] for b in blocks if b.get("runs"))
    assert [r["text"] for b in blocks for r in b.get("runs", []) if r.get("italic")] == [PARAGRAPHS[2]]
    assert book["stats"]["preserved_pages"] == book["stats"]["ocr_pages"] == 0


def assert_original(root, book):
    assert book["stats"]["preserved_pages"] == 1
    assert [b.get("src") for c in book["chapters"] for b in c["blocks"]] == ["page-1.jpg"]
    with fitz.open(root / "source.pdf") as doc:
        compare_sheet(doc[0], (root / "assets/page-1.jpg").read_bytes())


@pytest.mark.parametrize("angle", [90, 180, 270])
@pytest.mark.parametrize("cropped", [False, True])
def test_displayed_upright_prose_keeps_all_paragraphs_in_order(tmp_path, angle, cropped):
    assert_prose(convert(tmp_path, angle, cropped=cropped))


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_metadata_rotation_alone_keeps_original_paragraph_order(tmp_path, angle):
    assert_prose(convert(tmp_path, angle, case="metadata", cropped=True))


@pytest.mark.parametrize("angle,case", [
    (180, "vector"), (180, "bitmap"), (180, "annotation"), (180, "widget"),
    (180, "link"), (180, "mixed"), (90, "link"), (270, "bitmap"),
])
def test_ambiguous_rotation_retains_displayed_sheet(tmp_path, angle, case):
    book = convert(tmp_path, angle, case=case, cropped=True)
    assert_original(tmp_path, book)
    if case == "link":
        assert any(w["code"] == "links_review" for w in book["warnings"])


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_linked_sheet_never_crops_display_using_unrotated_margins(tmp_path, angle):
    book = convert(tmp_path, angle, case="link-folio", cropped=True)
    assert_original(tmp_path, book)
    codes = {w["code"] for w in book["warnings"]}
    assert "links_review" in codes
    assert not codes.intersection({"headers_removed", "preserved_margins_cropped"})


def test_explicit_facsimile_keeps_clean_rotated_sheet(tmp_path):
    assert_original(tmp_path, convert(tmp_path, 270, mode="facsimile", cropped=True))


def test_explicit_reflow_respects_request_on_ambiguous_sheet(tmp_path):
    book = convert(tmp_path, 90, mode="reflow", case="link")
    assert book["stats"]["preserved_pages"] == 0
    assert set(PARAGRAPHS) == {b["text"] for ch in book["chapters"] for b in ch["blocks"]}
    assert any(w["code"] == "complex_reflow" for w in book["warnings"])


def test_cropped_half_turn_reaches_downloads_in_order(tmp_path):
    book = convert(tmp_path, 180, cropped=True)
    assert_prose(book)
    epub = build_epub(book, tmp_path, tmp_path / "book.epub")
    paths = [epub]
    if tool_path("kepubify"):
        paths.append(build_kepub(epub, tmp_path / "book.kepub.epub"))
    for path in paths:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            assert ["".join(p.itertext()) for p in chapter.findall(".//{*}p")] == PARAGRAPHS
            assert "".join(chapter.find(".//{*}em").itertext()) == PARAGRAPHS[2]
