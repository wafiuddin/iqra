"""Fixed art must fit the original sheet, including split and repeated images."""
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import pytest
from PIL import Image

from backend import epub, fidelity, spreads, storage
from test_fidelity import changed, rejected
from test_illustrated_editions import extract


def atlas(folder):
    with pymupdf.open() as doc:
        for width, height in [(320, 480), (551, 320), (480, 320), (300, 300)]:
            page = doc.new_page(width=width, height=height)
            page.draw_rect((12, 12, width - 12, height - 12), width=3)
            page.draw_line((12, 12), (width - 12, height - 12))
        doc.save(folder / "source.pdf")
    book = extract(folder, mode="facsimile", page_direction="rtl", cover_page=3)
    pieces = spreads.split(book, [2], folder, folder / "split", percent=44)["chapters"][0]["blocks"]
    for piece in pieces:
        (folder / "split" / piece["src"]).replace(folder / "assets" / piece["src"])
    blocks = [b for chapter in book["chapters"] for b in chapter["blocks"]]
    blocks[1:2] = pieces
    blocks.append(dict(blocks[-1], id="repeated-map"))
    book["chapters"] = [dict(book["chapters"][0], blocks=blocks)]
    return book


@pytest.fixture(scope="module", params=["epub", "kepub"])
def fmt(request):
    if request.param == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to verify illustrated KEPUBs")
    return request.param


def publish(book, folder, fmt):
    path = epub.build_epub(book, folder, folder / "atlas.epub")
    if fmt == "kepub":
        path = epub.build_kepub(path, folder / "atlas.kepub.epub")
    return book, folder, path


@pytest.fixture(scope="module")
def illustrated(fmt, tmp_path_factory):
    folder = tmp_path_factory.mktemp("fixed")
    return publish(atlas(folder), folder, fmt)


def test_each_sheet_has_its_own_frame(illustrated):
    book, folder, path = illustrated
    assert fidelity.verify(book, folder, path) == {"images": 6, "blocks": 6}
    names = ["cover.jpg", "page-1.jpg", "page-2-right.png", "page-2-left.png",
             "page-3.jpg", "page-4.jpg", "page-4.jpg"]
    with ZipFile(path) as archive:
        for i, name in enumerate(names, 1):
            member = "EPUB/cover.xhtml" if i == 1 else f"EPUB/sheet-{i}.xhtml"
            doc = ET.fromstring(archive.read(member))
            assert doc.find(".//{*}img").get("src") == f"images/{name}"
            with Image.open(folder / "assets" / name) as saved:
                viewport = doc.find('.//{*}meta[@name="viewport"]')
                assert viewport.get("content") == f"width={saved.width}, height={saved.height}"
    with Image.open(folder / "assets/page-2-right.png") as right:
        width, height = right.size
    equivalent = changed(path, "EPUB/sheet-3.xhtml", f"width={width}, height={height}".encode(),
                         f"height={height},width={width}".encode())
    fidelity.verify(book, folder, equivalent)


def test_verification_reads_one_header_per_distinct_archive_image(illustrated, monkeypatch):
    book, folder, path = illustrated
    opened = []
    original = Image.open

    def header_only(member):
        opened.append(member.name)
        image = original(member)
        image.load = lambda: pytest.fail("The comparison decoded a full image")
        return image

    monkeypatch.setattr(Image, "open", header_only)
    fidelity.verify(book, folder, path)
    assert len(opened) == len(set(opened)) == 6
    assert all(name.startswith("EPUB/images/") for name in opened)


@pytest.mark.parametrize("member,case", [
    ("cover", "swapped"), ("sheet-2", "missing"), ("sheet-3", "wrong-half"),
    ("sheet-4", "duplicate"), ("sheet-5", "swapped"), ("sheet-7", "repeated"),
])
def test_identical_illustrations_in_the_wrong_frame(illustrated, member, case):
    book, folder, path = illustrated
    name = f"EPUB/{member}.xhtml"
    with ZipFile(path) as archive:
        meta = re.search(rb'<meta name="viewport"[^>]*>', archive.read(name)).group()
    width, height = re.search(rb'width=(\d+), height=(\d+)', meta).groups()
    if case == "missing":
        edited = b""
    elif case == "duplicate":
        edited = meta + meta
    elif case == "swapped":
        edited = meta.replace(b"width=" + width, b"width=" + height).replace(b"height=" + height, b"height=" + width)
    elif case == "wrong-half":
        with Image.open(folder / "assets/page-2-left.png") as left:
            edited = meta.replace(b"width=" + width, f"width={left.width}".encode())
    else:
        edited = meta.replace(b"width=" + width, f"width={int(width) - 1}".encode())
    rejected(book, folder, changed(path, name, meta, edited))


@pytest.mark.parametrize("before,after", [
    (b">pre-paginated</meta>", b">reflowable</meta>"),
    (b">none</meta>", b">both</meta>"),
    (b'<meta property="rendition:spread">none</meta>', b""),
    (b'idref="sheet-3"', b'idref="sheet-3" properties="rendition:spread-both"'),
    (b'idref="cover-page"', b'idref="cover-page" properties="rendition:layout-reflowable"'),
], ids=["layout", "spreads", "missing-spread", "sheet-override", "cover-override"])
def test_global_and_individual_sheet_layout_must_agree(illustrated, before, after):
    book, folder, path = illustrated
    rejected(book, folder, changed(path, "EPUB/package.opf", before, after))


def test_adding_a_caption_makes_the_same_art_reflowable(tmp_path, fmt):
    book = atlas(tmp_path)
    book["chapters"][0]["blocks"][0]["text"] = "A tall mast."
    book, folder, path = publish(book, tmp_path, fmt)
    fidelity.verify(book, folder, path)
    rejected(book, folder, changed(path, "EPUB/package.opf", b">reflowable</meta>", b">pre-paginated</meta>"))
