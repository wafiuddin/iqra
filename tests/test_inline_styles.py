"""Compare saved inline styles with the final text, including KEPUB positions."""
from copy import deepcopy
from uuid import uuid4
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import pymupdf
import pytest

from backend import epub, fidelity, storage
from backend.extract import extract_document
from backend.models import BookUpdate, Settings
from test_fidelity import changed, png, rejected


def log_pdf():
    """A print line with repeated words and a raised reference across two baselines."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=520, height=680)
        page.insert_text((55, 89), "Harbour log", fontname="hebo", fontsize=21)
        x = 55
        for value, font in [("Call ", "helv"), ("west", "hebo"), (" or west before ", "helv"),
                            ("sunset. Wait! Then listen.", "heit")]:
            page.insert_text((x, 138), value, fontname=font, fontsize=12)
            x += pymupdf.get_text_length(value, fontname=font, fontsize=12)
        page.insert_text((x, 133), "1", fontsize=7)
        page.insert_text((55, 175), "The pilot made a second crossing before the wind changed.", fontsize=12)
        page.insert_text((55, 610), "1 Signal at noon.", fontsize=8)
        return doc.tobytes()


def supplement():
    # Include user edits and non-paragraph runs with nested styles.
    def block(kind, text, **fields):
        return dict(type=kind, id=kind, text=text, source_page=2,
                    runs=[dict(text=text, italic=True, bold=True)], **fields)

    return dict(id="edited", title="Appendix", source_page=2, blocks=[
        block("toc-entry", "Signal & tide", target_page=1, page_label="i"),
        block("index-entry", "ڤلبوهن  3"),
        block("list-item", "Noon\xa0signal."),
        dict(id="quote", type="quote", source_page=2, text="Cafe\u0301\x02.", runs=[
            dict(text="Cafe\u0301\x02", italic=True, bold=True),
            dict(text=".", superscript=True, note_id="note-2-1")]),
        # An unnumbered note gains a generated return arrow before its text.
        dict(block("footnote", "Below the tower."), id="note-2-1"),
        block("image", "Figure 1. Landing.", src="dock.png"),
        dict(block("paragraph", "Old version"), text="Edited words without matching runs."),
    ])


@pytest.fixture(scope="module", params=["epub", "kepub"])
def log(request, tmp_path_factory):
    if request.param == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to verify KEPUB inline styles")
    folder = tmp_path_factory.mktemp("print")
    source = folder / "log.pdf"
    original = log_pdf()
    source.write_bytes(original)
    settings = Settings(cover_page=None, ocr="off").model_dump()
    book = extract_document(str(source), str(folder / "assets"), settings)
    assert source.read_bytes() == original
    book.update(id=uuid4().hex, settings=settings)
    (folder / "assets/dock.png").write_bytes(png("blue"))
    book["chapters"].append(supplement())
    book["chapters"] = BookUpdate(chapters=book["chapters"]).model_dump(exclude_none=True)["chapters"]
    path = epub.build_epub(book, folder, folder / "log.epub")
    if request.param == "kepub":
        path = epub.build_kepub(path, folder / "log.kepub.epub")
    return book, folder, path


def test_print_spans_and_kept_or_discarded_edits(log):
    book, folder, path = log
    paragraph = book["chapters"][0]["blocks"][1]
    assert paragraph["text"] == "Call west or west before sunset. Wait! Then listen.1"
    assert [r["text"] for r in paragraph["runs"] if r["bold"]] == ["west"]
    assert [r["text"] for r in paragraph["runs"] if r["italic"]] == ["sunset. Wait! Then listen."]
    assert [r["text"] for r in paragraph["runs"] if r["superscript"]] == ["1"]
    fidelity.verify(book, folder, path)
    with ZipFile(path) as archive:
        chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        emphasis = chapter.find(".//{*}em")
        if path.name.endswith(".kepub.epub"):
            assert [n.text for n in emphasis] == ["sunset. ", "Wait! ", "Then listen."]
        supplement = ET.fromstring(archive.read("EPUB/chapter-2.xhtml"))
        assert len(supplement.findall(".//{*}strong/{*}em")) == 6
    split = changed(path, "EPUB/chapter-1.xhtml", b"sunset. ", b"sunset.\n\t ")
    fidelity.verify(book, folder, split)
    regrouped = deepcopy(book)
    runs = regrouped["chapters"][0]["blocks"][1]["runs"]
    runs[3:4] = [dict(text=t, italic=True) for t in ["sun", "set. Wait! Then listen."]]
    fidelity.verify(regrouped, folder, path)


@pytest.mark.parametrize("case", ["italic", "superscript", "replacement", "moved", "punctuation", "extra"])
def test_same_printed_words_different_emphasis(log, case):
    def text(fragment):
        return "".join(ET.fromstring(b"<p>" + fragment + b"</p>").itertext())

    book, folder, path = log
    member = "EPUB/chapter-1.xhtml"
    with ZipFile(path) as archive:
        line = archive.read(member).split(b"<p>", 1)[1].split(b"</p>", 1)[0]
    if case == "moved":
        edited = line.replace(b"strong>", b"span>").replace(b" or west before ", b" or <strong>west</strong> before ")
    elif case == "punctuation":
        edited = line.replace(b"listen.", b"listen").replace(b"</em>", b"</em>.")
    elif case == "extra":
        edited = line.replace(b"Call ", b"<strong>Call</strong> ")
    else:
        old, new = {"italic": (b"em>", b"span>"), "superscript": (b"sup>", b"span>"),
                    "replacement": (b"strong>", b"em>")}[case]
        edited = line.replace(old, new)
    assert text(edited) == text(line)
    altered = changed(path, member, line, edited)
    rejected(book, folder, altered)


@pytest.mark.parametrize("kind", ["heading", "toc-entry", "index-entry", "list-item", "quote", "footnote", "image"])
def test_saved_style_change_disagrees_with_unchanged_download(log, kind):
    book, folder, path = log
    edited = deepcopy(book)
    block = next(b for chapter in edited["chapters"] for b in chapter["blocks"] if b["type"] == kind)
    assert block["runs"][0]["bold"]
    block["runs"][0]["bold"] = False
    rejected(edited, folder, path)
