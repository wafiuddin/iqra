"""Latin-first text needs its own Arabic font even without an RTL paragraph."""
from copy import deepcopy
from uuid import uuid4
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend import epub, fidelity, storage
from backend.models import BookUpdate, Settings
from test_rtl_epub import X, assert_links_resolve, contents, text


JAWI = "ڤراهو"
ARABIC = "زَيْد"
FONT = "fonts/NotoNaskhArabic-Regular.otf"


def inline_book(family="serif"):
    runs = [
        {"text": "A4 & "}, {"text": JAWI, "bold": True}, {"text": " or "},
        {"text": ARABIC, "italic": True}, {"text": " in 2026."},
        {"text": "1", "superscript": True, "note_id": "note-3-1"},
    ]
    chapter = dict(id="a", title="Field guide", source_page=3, blocks=[
        dict(id="a1", source_page=3, type="paragraph", text="".join(r["text"] for r in runs), runs=runs),
        dict(id="a2", source_page=4, type="quote", text="Look for <" + JAWI + "> at dawn."),
        dict(id="note-3-1", source_page=3, type="footnote", text="1 Read " + ARABIC + " aloud."),
    ])
    book = BookUpdate(chapters=[chapter], metadata={"title": "Field guide", "language": "ms-Latn"},
                      settings=Settings(cover_page=None, font_family=family, alignment="left")).model_dump(exclude_none=True)
    return dict(book, id=uuid4().hex)


@pytest.mark.parametrize("family", ["serif", "sans-serif"])
def test_inline_arabic_and_jawi_need_no_rtl_paragraph(tmp_path, family):
    book = inline_book(family)
    original = deepcopy(book)
    blocks = book["chapters"][0]["blocks"]
    standard = epub.build_epub(book, tmp_path, tmp_path / "inline.epub")
    with ZipFile(standard) as archive:
        assert "EPUB/" + FONT in archive.namelist()
    editions = [(standard, epub.validate_epub(standard))]
    if storage.tool_path("kepubify"):
        report = {}
        editions.append((epub.build_kepub(standard, tmp_path / "inline.kepub.epub", report), report))
    for path, report in editions:
        assert report["status"] == "passed"
        if storage.epubcheck_paths():
            assert any("0 fatals / 0 errors / 0 warnings" in item for item in report["messages"])
        fidelity.verify(book, tmp_path, path)
        docs, package, css = contents(path)
        assert package.findtext(".//{*}language") == "ms-Latn"
        assert package.find("{*}spine").get("page-progression-direction", "ltr") == "ltr"
        assert package.find('.//{*}item[@media-type="font/otf"]').get("href") == FONT
        assert "SIL OPEN FONT LICENSE" in css and FONT in css
        assert f'font-family: "Iqra Naskh", {family}' in css
        assert epub.book_css(book["settings"]) in css
        with ZipFile(path) as data:
            assert data.read("EPUB/" + FONT).startswith(b"OTTO")
        assert_links_resolve(docs)
        chapter = docs["EPUB/chapter-1.xhtml"]
        assert not any(node.get("dir") for node in chapter.iter())
        assert [text(p) for p in chapter.iter(X + "p")] == [b["text"] for b in blocks]
        assert [a.get("href") for a in chapter.iter(X + "a")] == ["#note-3-1", "#ref-note-3-1"]
        assert [text(span) for span in chapter.findall('.//{*}span[@class="naskh"]')] == [
            JAWI, ARABIC, JAWI, ARABIC]
        assert text(chapter.find(".//{*}strong")) == JAWI
        assert text(chapter.find(".//{*}em")) == ARABIC
        with fitz.open(path) as doc:
            doc.layout(width=480, height=640, fontsize=14)
            page = doc.resolve_link("EPUB/chapter-1.xhtml#page-3")[0]
            assert page >= 0
            spans = [s for b in doc[page].get_text("rawdict")["blocks"] for line in b["lines"] for s in line["spans"]]
            chars = [c for span in spans for c in span["chars"]]
            faces = [span["font"] for span in spans for _ in span["chars"]]
            value = "".join(c["c"] for c in chars)
            offsets = [c["bbox"][0] for c in chars]
            at = value.index(JAWI)
            assert "Naskh" in faces[at] and "Naskh" in faces[value.index(ARABIC)]
            assert "Naskh" not in faces[value.index("A4")] and "Naskh" not in faces[value.index("2026")]
            assert offsets[value.index("A4")] < offsets[at + len(JAWI) - 1] < offsets[at] < offsets[value.index("2026")]
    assert book == original


def test_joins_marks_numeric_return_and_titles_keep_their_text(tmp_path):
    book = inline_book()
    book["settings"]["page_direction"] = "rtl"
    chapter = book["chapters"][0]
    chapter["title"] = "Field guide · " + JAWI
    lead, quote, note = chapter["blocks"]
    lead["text"] = lead["text"][:-1] + "١"
    lead["runs"][-1]["text"] = "١"
    quote["text"] = "Read ز\u200dيْد or ز\u200cيْد."
    note["text"] = "١. See " + JAWI
    path = epub.build_epub(book, tmp_path, tmp_path / "turned.epub")
    paths = [path]
    if storage.tool_path("kepubify"):
        paths.append(epub.build_kepub(path, tmp_path / "turned.kepub.epub"))
    for path in paths:
        fidelity.verify(book, tmp_path, path)
        docs, package, _ = contents(path)
        assert package.find("{*}spine").get("page-progression-direction") == "rtl"
        root = docs["EPUB/chapter-1.xhtml"]
        assert not root.get("dir")
        assert text(docs["EPUB/nav.xhtml"].find('.//{*}nav[@id="toc"]//{*}a')) == chapter["title"]
        assert text(root.find('.//{*}h1/{*}span[@class="naskh"]')) == JAWI
        assert [text(s) for s in root.findall('.//{*}blockquote//{*}span[@class="naskh"]')] == [
            "ز\u200dيْد", "ز\u200cيْد"]
        back = root.find('.//{*}a[@href="#ref-note-3-1"]')
        assert back.get("aria-label") == "Back to reference ١" and text(back) == "١"


def test_old_run_text_cannot_inject_a_font_after_editing(tmp_path):
    book = inline_book()
    chapter = book["chapters"][0]
    chapter["blocks"] = [dict(chapter["blocks"][0], text="Four books.")]
    path = epub.build_epub(book, tmp_path, tmp_path / "edited.epub")
    fidelity.verify(book, tmp_path, path)
    docs, package, css = contents(path)
    assert package.find('.//{*}item[@media-type="font/otf"]') is None
    assert css == epub.book_css(book["settings"])
    assert text(docs["EPUB/chapter-1.xhtml"].find(".//{*}p")) == "Four books."
