"""Use the authored paragraphs as ground truth, including around illustrations."""
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import pytest

from backend.demo import SAMPLES, create_demo_pdf
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Settings
from backend.storage import tool_path


@pytest.mark.parametrize("sample", ["moon", "tide", "garden", "cloud"])
def test_story_paragraphs_match_the_authored_breaks(tmp_path, sample):
    source = tmp_path / "source.pdf"
    create_demo_pdf(source, sample)
    result = extract_document(str(source), str(tmp_path / "assets"), Settings().model_dump())
    chapters = result["chapters"][1:]
    assert len(chapters) == len(SAMPLES[sample].chapters)
    for chapter, (_, paragraphs) in zip(chapters, SAMPLES[sample].chapters):
        body = [b["text"] for b in chapter["blocks"] if b["type"] == "paragraph"
                and b["source_page"] == chapter["source_page"] and not b["text"].startswith("CHAPTER ")]
        assert body == paragraphs


ROWS = [
    "On a Monday morning, our friends packed their bags and took the last",
    "boat to the island. The sea was almost flat.",
    "We took the path past the old watchtower",
    "and there the keeper showed us an extra-",
    "ordinary lantern. It was still burning brightly when the sun came up.",
]
ENDING = "We went home at daybreak."


def wrapped_page(path, side):
    with pymupdf.open() as doc:
        page = doc.new_page(width=432, height=648)
        if side:
            x = 42 if side == "left" else 268
            image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 244, 108), False)
            image.clear_with(120)
            page.insert_image((x, 104, x + 122, 158), pixmap=image)
        for index, row in enumerate(ROWS):
            left = 176 if side != "right" and 1 <= index <= 3 else 42
            page.insert_text((left, 100 + index * 19), row, fontsize=12,
                             fontname="tiit" if index == 2 else "tiro")
        page.insert_text((42, 212), ENDING, fontsize=12, fontname="tiro")
        doc.save(path)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("images", [True, False])
def test_prose_flows_past_a_side_illustration(tmp_path, side, images):
    source = tmp_path / "source.pdf"
    wrapped_page(source, side)
    settings = Settings(cover_page=None, include_images=images, dehyphenate=images).model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings)
    blocks = result["chapters"][0]["blocks"]
    expected = " ".join(ROWS)
    if settings["dehyphenate"]:
        expected = expected.replace("extra- ordinary", "extraordinary")
    assert [b["text"] for b in blocks] == ([expected, "", ENDING] if images else [expected, ENDING])
    assert [r["text"] for r in blocks[0]["runs"] if r.get("italic")] == [ROWS[2]]
    assert result["stats"]["images"] == int(images)
    book = dict(result, id=uuid.uuid4().hex, settings=settings)
    epub = build_epub(book, tmp_path, tmp_path / "book.epub")
    files = [epub]
    if tool_path("kepubify"):
        files.append(build_kepub(epub, tmp_path / "book.kepub.epub"))
    for path in files:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            assert ["".join(p.itertext()) for p in chapter.findall(".//{*}p")] == [expected, ENDING]
            assert "".join(chapter.find(".//{*}em").itertext()) == ROWS[2]
            assert len(chapter.findall(".//{*}img")) == int(images)


def test_large_indent_without_artwork_is_not_a_wrap(tmp_path):
    source = tmp_path / "source.pdf"
    wrapped_page(source, None)
    result = extract_document(str(source), str(tmp_path / "assets"), {"cover_page": None})
    blocks = result["chapters"][0]["blocks"]
    assert blocks[0]["text"] == ROWS[0]
    assert blocks[-2]["text"] == ROWS[-1]
