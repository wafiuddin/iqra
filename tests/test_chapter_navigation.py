"""The table of contents must visit the start of each saved chapter in order."""
from copy import deepcopy
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from PIL import Image
import pytest

from backend import epub, fidelity, storage
from backend.models import BookUpdate, Settings
from test_fidelity import changed, rejected


def publish(folder, fmt, chapters, source="none", cover=None):
    if fmt == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to check chapter labels in KEPUB spans")
    settings = Settings(cover_page=cover, page_direction="rtl" if cover else "ltr")
    book = BookUpdate(chapters=chapters, metadata=dict(title="Coastal atlas"),
                      settings=settings).model_dump(exclude_none=True)
    book.update(id=uuid4().hex, cover={"source": source})
    path = epub.build_epub(book, folder, folder / "maps.epub")
    if fmt == "kepub":
        path = epub.build_kepub(path, folder / "maps.kepub.epub")
    return book, folder, path


def atlas(folder, fmt, source, cover):
    assets = folder / "assets"
    assets.mkdir()
    for name, color in [("page-1.jpg", "red"), ("page-2-left.png", "pink"),
                        ("page-2-right.png", "green"), ("page-3.jpg", "navy")]:
        Image.new("RGB", (120, 180), color).save(assets / name)
    if source == "pdf":
        (assets / "cover.jpg").write_bytes((assets / f"page-{cover}.jpg").read_bytes())
    else:
        Image.new("RGB", (120, 180), "purple").save(assets / "cover.jpg")

    def sheet(name, number):
        return dict(id=name.replace(".", "-"), source_page=number, type="image", src=name)

    return publish(folder, fmt, [
        dict(id="arrival", source_page=1, title="First Map", blocks=[sheet("page-1.jpg", 1)]),
        dict(id="spread", source_page=2, title="Twin Rivers", blocks=[
            sheet("page-2-left.png", 2), sheet("page-2-right.png", 2)]),
        dict(id="last", source_page=3, title="Last Map", blocks=[sheet("page-3.jpg", 3)]),
    ], source, cover)


@pytest.fixture(scope="module", params=["epub", "kepub"])
def later_cover(request, tmp_path_factory):
    return atlas(tmp_path_factory.mktemp("later-cover"), request.param, "pdf", 3)


def check_atlas(book, folder, path):
    fidelity.verify(book, folder, path)
    with ZipFile(path) as archive:
        nav = ET.fromstring(archive.read("EPUB/nav.xhtml"))
        toc = nav.findall('.//{*}nav[@id="toc"]//{*}a')
        ncx = ET.fromstring(archive.read("EPUB/toc.ncx"))
        points = ncx.findall(".//{*}navPoint")
        starts = [("".join(a.itertext()), a.get("href")) for a in toc]
        assert starts == [(p.findtext("{*}navLabel/{*}text"), p.find("{*}content").get("src")) for p in points]
        return starts


def test_later_map_stays_in_order_after_choosing_it_as_the_cover(later_cover):
    assert check_atlas(*later_cover) == [
        ("First Map", "sheet-2.xhtml"), ("Twin Rivers", "sheet-3.xhtml"), ("Last Map", "sheet-5.xhtml")]


def test_a_stale_fixed_chapter_can_agree_across_all_files(later_cover):
    book, folder, path = later_cover
    renamed = deepcopy(book)
    renamed["chapters"][1]["title"] = "New title in the saved book"
    rejected(renamed, folder, path)


@pytest.mark.parametrize("member, before, after", [
    ("nav.xhtml", b"Twin Rivers", b"Lost Map"),
    ("nav.xhtml", b'href="sheet-3.xhtml"', b'href="sheet-4.xhtml"'),
    ("toc.ncx", b"Twin Rivers", b"Lost Map"),
    ("toc.ncx", b'src="sheet-3.xhtml"', b'src="sheet-4.xhtml"'),
    ("sheet-3.xhtml", b"Twin Rivers", b"Lost Map"),
    ("sheet-4.xhtml", b"Twin Rivers", b"Lost Map"),
    ("cover.xhtml", b"<title>Coastal atlas</title>", b"<title>Other atlas</title>"),
    ("toc.ncx", b"Coastal atlas", b"Other atlas"),
    ("toc.ncx", b'playOrder="2"', b'playOrder="4"'),
    ("package.opf", b'toc="ncx"', b'toc="css"'),
], ids=["toc-title", "toc-second-half", "ncx-title", "ncx-second-half", "first-sheet", "second-sheet",
        "cover-title", "ncx-book-title", "ncx-order", "ncx-not-selected"])
def test_structurally_valid_labels_and_destinations_can_disagree_with_the_book(later_cover, member, before, after):
    book, folder, path = later_cover
    rejected(book, folder, changed(path, "EPUB/" + member, before, after))


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
@pytest.mark.parametrize("source", ["pdf", "upload"])
def test_only_a_matching_opening_cover_consumes_the_first_sheet(tmp_path, fmt, source):
    starts = check_atlas(*atlas(tmp_path, fmt, source, 1))
    if source == "pdf":
        assert starts == [("Twin Rivers", "sheet-2.xhtml"), ("Last Map", "sheet-4.xhtml")]
    else:
        assert starts == [("First Map", "sheet-2.xhtml"), ("Twin Rivers", "sheet-3.xhtml"),
                          ("Last Map", "sheet-5.xhtml")]


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_repeated_titles_and_shared_page_numbers_keep_independent_destinations(tmp_path, fmt):
    title = 'Low & high "tides"'
    chapters = [
        dict(id="flow", title=title, source_page=2, blocks=[
            dict(type="paragraph", source_page=2, source_end_page=4, id="wave", text="Over the wave.")]),
        dict(id="ebb", title=title, source_page=4, blocks=[
            dict(type="paragraph", source_page=4, id="log", text="Lower tides.")]),
        dict(id="change", title="مساء", source_page=4, blocks=[
            dict(type="paragraph", source_page=4, id="last", text="The final line.")]),
    ]
    book, folder, path = publish(tmp_path, fmt, chapters)
    assert check_atlas(book, folder, path) == [(title, "chapter-1.xhtml"), (title, "chapter-2.xhtml"),
                                               ("مساء", "chapter-3.xhtml")]
    for member in ("nav.xhtml", "toc.ncx"):
        rejected(book, folder, changed(path, "EPUB/" + member, b'="chapter-2.xhtml"', b'="chapter-1.xhtml"'))
