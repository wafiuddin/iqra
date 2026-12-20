"""Correct text can still take a reader to another, perfectly valid location."""
from copy import deepcopy
from uuid import uuid4
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import pytest

from backend import epub, fidelity, storage
from backend.models import BookUpdate, Settings
from test_fidelity import changed, rejected


def row(index, target=None):
    return dict(id=f"row-{index}", type="toc-entry", source_page=1, text=f"Log {index}",
                target_page=target, page_label=str(index))


def reference(number, *, kind="paragraph"):
    text = f"Log entry {number}."
    return dict(id=f"log{number}", type=kind, source_page=2, text=text + str(number), runs=[
        dict(text=text, italic=True), dict(text=str(number), superscript=True, note_id=f"note-2-{number}")],
    )


def note(number):
    return dict(id=f"note-2-{number}", type="footnote", source_page=2, text=f"{number} Tide heights.")


@pytest.fixture(scope="module", params=["epub", "kepub"])
def journal(request, tmp_path_factory):
    if request.param == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to exercise the KEPUB output")
    root = tmp_path_factory.mktemp("links")
    # Destination 3 belongs to a paragraph that starts on page 2. Page 4 has
    # a block of its own and takes priority over the continuation from 2.
    contents = [row(2, 2), row(3, 3), row(4, 4), row(5, 5), row(6)]
    body = [
        reference(1), reference(2, kind="quote"),
        dict(reference(3), source_end_page=4),
        dict(id="extra", type="paragraph", source_page=2, text="Also note 3",
             runs=[dict(text="Also note "), dict(text="3", superscript=True, note_id="note-2-3")]),
        reference(4),  # Footnote 4 is in a different saved chapter.
        dict(reference(5), text="Marker edited."),  # Stale formatted runs.
        reference(6, kind="list-item"),
        note(1), note(2), note(3), note(5), dict(note(6), text="A note without a number."), note(7),
    ]
    book = BookUpdate(chapters=[
        dict(id="index", source_page=1, title="Wind chart", blocks=contents),
        dict(id="north", source_page=2, title="North Ledge", blocks=body),
        dict(id="south", source_page=4, title="South Ledge", blocks=[
            dict(id="south1", type="paragraph", source_page=4, text="The light moved."),
            dict(note(4), source_page=4),
        ]),
    ], settings=Settings(cover_page=None), metadata=dict(title="Changing Tides")).model_dump(exclude_none=True)
    book["id"] = uuid4().hex
    archive = epub.build_epub(book, root, root / "chart.epub")
    if request.param == "kepub":
        archive = epub.build_kepub(archive, root / "chart.kepub.epub")
    return book, root, archive


def test_partial_ranges_shared_labels_and_unlinked_notes(journal):
    book, folder, path = journal
    fidelity.verify(book, folder, path)
    with ZipFile(path) as archive:
        printed = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        labels = printed.findall('.//*[@class="toc-row"]')
        assert [link.get("href") for link in labels] == [
            "chapter-2.xhtml#page-2", "chapter-2.xhtml#page-2", "chapter-3.xhtml#page-4", None, None]
        chapter = ET.fromstring(archive.read("EPUB/chapter-2.xhtml"))
        assert [link.get("href") for link in chapter.findall(".//{*}a")] == [
            "#note-2-1", "#note-2-2", "#note-2-6", "#ref-note-2-1", "#ref-note-2-2", "#ref-note-2-6"]


@pytest.mark.parametrize("index,target", [(1, 4), (1, None), (3, 2), (4, 4)])
def test_stale_row_links_disagree_with_the_saved_edition(journal, index, target):
    book, folder, path = journal
    edited = deepcopy(book)
    row = edited["chapters"][0]["blocks"][index]
    row["target_page"] = target
    rejected(edited, folder, path)


@pytest.mark.parametrize("chapter,before,after", [
    (1, b'href="chapter-3.xhtml#page-4"', b'href="chapter-2.xhtml#page-2"'),
    (1, b' href="chapter-3.xhtml#page-4"', b''),
    (2, b'href="#note-2-1"', b'href="#note-2-2"'),
    (2, b'href="#ref-note-2-2"', b'href="#ref-note-2-1"'),
    (2, b'href="#ref-note-2-6"', b'href="#ref-note-2-1"'),
    (2, b'aria-label="Back to reference 1"', b'aria-label="Back to reference 2"'),
    (2, b'epub:type="noteref" id="ref-note-2-2"', b'id="ref-note-2-2"'),
], ids=["printed-row", "unlinked-row", "wrong-note", "wrong-return", "generated-return", "return-label", "untyped-reference"])
def test_structurally_valid_redirects_are_rejected(journal, chapter, before, after):
    book, folder, path = journal
    altered = changed(path, f"EPUB/chapter-{chapter}.xhtml", before, after)
    rejected(book, folder, altered)
