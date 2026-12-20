"""A page link can resolve successfully seven screens away from the right block."""
import re
from uuid import uuid4
from zipfile import ZipFile

import pymupdf
import pytest
from PIL import Image

from backend import epub, fidelity, storage
from backend.models import BookUpdate, Settings
from test_fidelity import changed, rejected


def publish(root, fmt, chapters, **settings):
    if fmt == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to check exported spans")
    book = BookUpdate(chapters=chapters, settings=Settings(**settings),
                      metadata=dict(title="Changing Tides")).model_dump(exclude_none=True)
    book["id"] = uuid4().hex
    path = epub.build_epub(book, root, root / "chart.epub")
    if fmt == "kepub":
        path = epub.build_kepub(path, root / "chart.kepub.epub")
    return book, root, path


@pytest.fixture(scope="module", params=["epub", "kepub"])
def journal(request, tmp_path_factory):
    root = tmp_path_factory.mktemp("source")
    assets = root / "assets"
    assets.mkdir()
    Image.new("RGB", (160, 90), "navy").save(assets / "plate.png")
    log = [
        dict(id="first", type="heading", source_page=2, text="North Ledge"),
        dict(id="wind", type="paragraph", source_page=2, text="Harbour log.1", runs=[
            dict(text="Harbour log."), dict(text="1", superscript=True, note_id="note-2-1")]),
        *[dict(id=f"line-{i}", type="paragraph", source_page=2,
               text="Some boats were left high on the shore in the evening. " * 4) for i in range(30)],
        dict(id="final", type="paragraph", source_page=2, source_end_page=4, text="The light moved."),
        dict(id="note-2-1", type="footnote", source_page=2, text="1 Low tide."),
    ]
    more = [dict(id=f"spot-{n}", type=kind, source_page=n, text=f"Sailing log {n}.")
            for n, kind in enumerate(["list-item", "quote", "index-entry", "footnote"], 4)]
    more.append(dict(id="photo", type="image", source_page=8, src="plate.png", text="The blue chart."))
    chapters = [
        dict(id="index", title="Wind chart", source_page=1, blocks=[
            dict(id="row", type="toc-entry", source_page=1, text="North Ledge", target_page=2)]),
        dict(id="north", title="North Ledge", source_page=2, blocks=log),
        dict(id="south", title="South Ledge", source_page=4, blocks=more),
        dict(id="last", title="More details", source_page=8, blocks=[
            dict(id="second", type="paragraph", source_page=8, text="The next chapter shares this page.")]),
    ]
    return publish(root, request.param, chapters, cover_page=None)


def test_page_marker_on_a_note_instead_of_the_first_heading(journal):
    book, folder, path = journal
    fidelity.verify(book, folder, path)
    member = "EPUB/chapter-2.xhtml"
    with ZipFile(path) as archive:
        source = archive.read(member)
    marker, = re.findall(b'<span id="page-2"[^>]*(?:/>|></span>)', source)
    target = b'id="note-2-1"><p>'
    moved = source.replace(marker, b"").replace(target, target + marker)
    altered = changed(path, member, source, moved)

    def screen(file):
        with pymupdf.open(file) as reader:
            reader.layout(width=360, height=740, fontsize=16)
            index = reader.resolve_link("EPUB/chapter-2.xhtml#page-2")[0]
            assert 0 <= index < len(reader)
            return index, reader[index].get_text()

    before, first = screen(path)
    after, last = screen(altered)
    assert "North Ledge" in first and "North Ledge" not in last and after > before
    rejected(book, folder, altered)


@pytest.mark.parametrize("member,before,after", [
    ("chapter-2.xhtml", b'aria-label="2"', b'aria-label="8"'),
    ("chapter-2.xhtml", b'role="doc-pagebreak"', b'role="doc-pagebreak" hidden="hidden"'),
    ("chapter-2.xhtml", b'epub:type="pagebreak"', b'epub:type="subtitle"'),
    ("nav.xhtml", b'>3<', b'>9<'),
    ("nav.xhtml", b'href="chapter-3.xhtml#page-4"', b'href="chapter-2.xhtml#page-2"'),
    ("nav.xhtml", b'epub:type="page-list"', b'epub:type="lot"'),
], ids=["marker-label", "hidden", "marker-semantics", "continuation-label", "redirect", "missing-list"])
def test_page_lists_and_source_labels_must_match_the_saved_edition(journal, member, before, after):
    book, folder, path = journal
    rejected(book, folder, changed(path, "EPUB/" + member, before, after))


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_both_halves_keep_their_source_id_but_page_list_visits_the_first_half(tmp_path, fmt):
    assets = tmp_path / "assets"
    assets.mkdir()
    for name, color in [("cover.jpg", "red"), ("page-1.jpg", "red"),
                        ("page-2-left.png", "blue"), ("page-2-right.png", "yellow")]:
        Image.new("RGB", (120, 180), color).save(assets / name)
    blocks = [dict(id="cover", type="image", source_page=1, src="page-1.jpg"),
              dict(id="left", type="image", source_page=2, src="page-2-left.png"),
              dict(id="right", type="image", source_page=2, src="page-2-right.png")]
    chapter = dict(id="maps", source_page=1, title="Maps", blocks=blocks)
    book, folder, path = publish(tmp_path, fmt, [chapter], page_direction="rtl", cover_page=1)
    fidelity.verify(book, folder, path)
    rejected(book, folder, changed(path, "EPUB/nav.xhtml", b"sheet-2.xhtml#page-2", b"sheet-3.xhtml#page-2"))
    # The second half is never the source-list target. Its local marker is
    # still part of the sheet and must remain attached to that section.
    rejected(book, folder, changed(path, "EPUB/sheet-3.xhtml", b'id="page-2"', b'id="page-3"'))
