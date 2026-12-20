"""Follow the actual newspaper gutter even when it misses the centre of the page."""
import random
from uuid import uuid4
from zipfile import ZipFile

import pymupdf
import pytest

from backend import fidelity, storage
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Settings
from test_illustrated_editions import compare_sheet, spine


TITLE = "THE MIDNIGHT FERRIES OF THE NORTHERN SHORE"
BANNER = "A SECOND REPORT FROM THE LIGHTHOUSE AT DAWN"
LOCAL = "The Next Journey"
ITALIC = {"L03", "L09", "R04", "R10"}


def lanes(right_x):
    left = ("Mira checks the tide beside the red ferry before heading out." if right_x > 350
            else "Mira checks the tide before every trip.")
    right = ("Bea follows the trail of tiny lanterns." if right_x > 350
             else "Bea follows the trail of tiny lanterns beyond the jetty.")
    return ([f"L{i:02d} {left}" for i in range(1, 13)], [f"R{i:02d} {right}" for i in range(1, 13)])


def newspaper_pdf(right_x=267, mid="none"):
    """Original four-word-plus rows, deliberately drawn out of reading order."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=612, height=792)
        doc.set_metadata({"title": TITLE, "author": "The Harbour Gazette"})
        page.insert_text((40, 70), TITLE, fontsize=18)
        if mid != "none":
            page.insert_text((40, 390), BANNER if mid == "crossing" else LOCAL, fontsize=18)
        rows = []
        for x, lines in zip((40, right_x), lanes(right_x)):
            for i, text in enumerate(lines):
                rows.append((x, 124 + 33 * i + (102 if i >= 6 else 0), text))
        random.Random(4027).shuffle(rows)
        for x, y, text in rows:
            page.insert_text((x, y), text, fontsize=10, fontname="heit" if text[:3] in ITALIC else "helv")
        return doc.tobytes(deflate=True)


def reading_order(right_x, mid):
    left, right = lanes(right_x)
    if mid == "crossing":
        return [TITLE, *left[:6], *right[:6], BANNER, *left[6:], *right[6:]]
    if mid == "short":
        left.insert(6, LOCAL)  # A left-column subheading leaves the right column intact.
    return [TITLE, *left, *right]


def check_source(source, right_x, expected):
    with pymupdf.open(source) as doc:
        page = doc[0]
        rows = [line for block in page.get_text("dict")["blocks"] for line in block["lines"]]
        boxes = {"".join(s["text"] for s in line["spans"]): line["bbox"] for line in rows}
        assert sorted(boxes) == sorted(expected) and len(rows) == len(expected)
        assert list(boxes) != expected
        left, right = lanes(right_x)
        for a, b in zip(left, right):
            assert boxes[b][0] - boxes[a][2] > 35
            assert abs(boxes[a][1] - boxes[b][1]) < 1
            if right_x == 267:
                assert boxes[b][0] < page.rect.width / 2 < boxes[b][2]
            if right_x == 372:
                assert boxes[a][0] < page.rect.width / 2 < boxes[a][2]
        for heading in (TITLE, BANNER):
            if heading in boxes:
                assert boxes[heading][0] < boxes[left[0]][2] < right_x < boxes[heading][2]
        if LOCAL in boxes:
            assert boxes[LOCAL][2] < boxes[left[0]][2]


def assert_order(parts, italic, expected, markers):
    assert " ".join(" ".join(parts).split()) == " ".join(expected)
    assert " ".join(" ".join(italic).split()) == " ".join(t for t in expected if t[:3] in markers)


@pytest.mark.parametrize("right_x, mid", [
    (267, "none"), (372, "none"), (325, "none"),
    (267, "short"), (267, "crossing"), (372, "crossing"), (325, "crossing"),
])
def test_newspaper_reading_order_in_saved_text_and_archives(tmp_path, right_x, mid):
    source = tmp_path / "newspaper.pdf"
    original = newspaper_pdf(right_x, mid)
    source.write_bytes(original)
    expected = reading_order(right_x, mid)
    check_source(source, right_x, expected)
    check_edition(tmp_path, source, original, expected)


def check_edition(tmp_path, source, original, expected, italic=ITALIC, preserve=False, mode="auto"):
    settings = Settings(cover_page=None, mode=mode).model_dump()
    extracted = extract_document(str(source), str(tmp_path / "assets"), settings)
    book = dict(extracted, id=uuid4().hex, settings=settings)
    blocks = [b for c in book["chapters"] for b in c["blocks"]]
    kept = book["stats"]["preserved_pages"]
    assert kept == int(preserve)
    if kept:
        assert [b["src"] for b in blocks] == ["page-1.jpg"]
        sheet = (tmp_path / "assets/page-1.jpg").read_bytes()
        with pymupdf.open(source) as doc:
            compare_sheet(doc[0], sheet)
    else:
        assert [b["text"] for b in blocks] == expected
        assert [r["text"] for b in blocks for r in b.get("runs", []) if r.get("italic")] == [
            t for t in expected if t[:3] in italic]

    epub = build_epub(book, tmp_path, tmp_path / "news.epub")
    paths = [epub]
    if storage.tool_path("kepubify"):
        paths.append(build_kepub(epub, tmp_path / "news.kepub.epub"))
    for path in paths:
        assert validate_structure(path) == []
        fidelity.verify(book, tmp_path, path)
        with ZipFile(path) as archive:
            _, documents = spine(archive)
            # A KEPUB without cover art can have a separate blank title sheet.
            chapters = [section for root in documents for section in
                        root.findall('.//{*}section[@{http://www.idpf.org/2007/ops}type="chapter"]')]
            if kept:
                images = [img.get("src") for chapter in chapters for img in chapter.findall(".//{*}img")]
                assert images == ["images/page-1.jpg"]
                assert archive.read("EPUB/" + images[0]) == sheet
            else:
                nodes = [node for chapter in chapters for node in chapter.iter()]
                texts = ["".join(n.itertext()) for n in nodes if n.tag.rsplit("}", 1)[-1] in ("h1", "h2", "h3", "p")]
                styles = ["".join(n.itertext()) for n in nodes if n.tag.endswith("}em")]
                assert_order(texts, styles, expected, italic)
    assert source.read_bytes() == original
    return book
