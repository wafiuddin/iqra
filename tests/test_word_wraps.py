"""Compare punctuation, emphasis and page provenance at a real PDF wrap."""
from pathlib import Path
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import pytest

from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Chapter, Settings
from backend.storage import tool_path


def convert(root, left, right, across, *, enabled=True, near_bottom=True):
    source = root / "wrap.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        y = 690 if across and near_bottom else 140
        # Helvetica maps soft hyphens to ASCII. Draw only the break with a
        # font that preserves its actual Unicode value across platforms.
        special = left.endswith(("\u2011", "\xad"))
        text = left[:-1] if special else left
        page.insert_text((55, y), text, fontsize=12)
        if special:
            naskh = Path(__file__).parents[1] / "frontend/public/fonts/NotoNaskhArabic-Regular.otf"
            font = pymupdf.Font(fontfile=str(naskh)) if left.endswith("\u2011") else pymupdf.Font("cjk")
            page.insert_font(fontname="mark", fontbuffer=font.buffer)
            page.insert_text((55 + pymupdf.get_text_length(text, fontsize=12), y), left[-1], fontsize=12, fontname="mark")
        if across:
            page = doc.new_page()
        page.insert_text((55, 72 if across else y + 18), right, fontsize=12, fontname="heit")
        doc.save(source)
    with pymupdf.open(source) as doc:
        assert [row for page in doc for row in page.get_text().splitlines()] == [left, right]
    settings = Settings(cover_page=None, dehyphenate=enabled).model_dump()
    result = extract_document(str(source), str(root / "assets"), settings)
    return dict(result, id=uuid.uuid4().hex, settings=settings)


@pytest.mark.parametrize("across", [False, True], ids=["line", "page"])
@pytest.mark.parametrize("left,right,expected", [
    ("Kami membaca buku-", "buku di taman.", "Kami membaca buku-buku di taman."),
    ("Anak-", "anak datang dari desa.", "Anak-anak datang dari desa."),
    ("A well-known singer and a well-", "known writer met.", "A well-known singer and a well-known writer met."),
    ("A well\u2011", "known visitor arrived.", "A well\u2011known visitor arrived."),
    ("An extra\xad", "ordinary discovery.", "An extraordinary discovery."),
    ("See https://example.org/field-", "notes/1908 for details.", "See https://example.org/field-notes/1908 for details."),
    ("The records for 1940-", "1945 are complete.", "The records for 1940-1945 are complete."),
], ids=["malay", "indonesian", "printed-compound", "nonbreaking", "soft", "url", "years"])
def test_wrapped_text_reaches_both_editions(tmp_path, left, right, expected, across):
    book = convert(tmp_path, left, right, across)
    chapter, = book["chapters"]
    Chapter.model_validate(chapter)
    block, = chapter["blocks"]
    assert block["type"] == "paragraph"
    assert block["text"] == "".join(run["text"] for run in block["runs"]) == expected
    assert [run["text"] for run in block["runs"] if run.get("italic")] == [right]
    assert block["source_page"] == 1 and block.get("source_end_page", 1) == (2 if across else 1)
    epub = build_epub(book, tmp_path, tmp_path / "wrap.epub")
    editions = [epub]
    if tool_path("kepubify"):
        editions.append(build_kepub(epub, tmp_path / "wrap.kepub.epub"))
    for path in editions:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            xml = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            assert ["".join(p.itertext()) for p in xml.findall(".//{*}p")] == [expected]
            assert "".join(xml.find(".//{*}em").itertext()) == right


@pytest.mark.parametrize("left,right,enabled,expected", [
    ("See pages 12-", "15 for details.", True, "See pages 12-15 for details."),
    ("Kami bertemu ibu-", "ibu di taman.", True, "Kami bertemu ibu-ibu di taman."),
    ("An extra-", "ordinary moment.", True, "An extraordinary moment."),
    ("An extra-", "ordinary moment.", False, "An extra- ordinary moment."),
    ("He laughed ha-", "ha at the joke.", True, "He laughed haha at the joke."),
    ("The re-creationist chose re-", "creation.", True, "The re-creationist chose recreation."),
    ("A re-creation and recreation, then re-", "creation again.", True,
     "A re-creation and recreation, then recreation again."),
], ids=["range", "three-letters", "enabled", "disabled", "short-repeat", "partial-match", "conflict"])
def test_local_wrap_evidence_and_setting(tmp_path, left, right, enabled, expected):
    book = convert(tmp_path, left, right, False, enabled=enabled)
    block, = book["chapters"][0]["blocks"]
    assert block["text"] == "".join(r["text"] for r in block["runs"]) == expected


@pytest.mark.parametrize("left,right,near_bottom", [
    ("See pages 12-", "15 for details.", True),
    ("The records for 1940-", "1945 are complete.", False),
])
def test_numeric_page_start_needs_a_year_range_and_both_page_edges(tmp_path, left, right, near_bottom):
    book = convert(tmp_path, left, right, True, near_bottom=near_bottom)
    assert [(b["source_page"], b["text"]) for b in book["chapters"][0]["blocks"]] == [(1, left), (2, right)]
