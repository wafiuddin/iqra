"""Read both finished notebook files back from the archive without using a library."""
from copy import deepcopy
from io import BytesIO
from uuid import UUID, uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from backend import epub, fidelity, notebook_export, storage, worker
from backend.models import BookUpdate


def _book(language="en"):
    return {
        "id": uuid4().hex, "metadata": {"title": "Paper & Ink <2026>", "author": "Mira Tan",
                                         "language": language, "description": "Private source description"},
        "metadata_detection": {"author": {"value": "Mira Tan", "role": "editor"}},
        "settings": {"cover_page": 1, "line_height": 1.7, "page_direction": "auto"},
        "cover": {"source": "upload"},
        "chapters": [{"title": "Private chapter", "blocks": [{"text": "Unselected source text"}]}],
        "exports": {"epub": "Original download"}, "status": "ready",
    }


def _entry(chapter, page, quote="", note="", *, end=None, side=None, start=0):
    return dict(id=uuid4().hex, kind="passage" if quote else "bookmark", chapter_id=chapter,
                chapter_title="باب ٢", block_id="private-anchor", page=page, end_page=end or page,
                side=side, start=start, quote=quote, note=note)


def _text(node):
    return "".join(node.itertext())


@pytest.mark.parametrize("language", ["en", "ms-Arab"])
@pytest.mark.parametrize("format_", ["epub", pytest.param("kepub", marks=pytest.mark.skipif(
    not storage.tool_path("kepubify"), reason="Install kepubify to compare the KEPUB notebook"))])
def test_read_back_selected_text_notes_page_spans_and_duplicate_chapter_titles(language, format_, monkeypatch):
    book = _book(language)
    arabic = "تَحْتَ القمر «نور» PDF 2026 (١٢)."
    jawi = "ايني بوکو مليايو. PDF 2026 دان EPUB."
    latin = '“One & two…” <A>  Café e\u0301 📖'
    note = 'Bandingkan <script> & "petikan".\n\n' + jawi
    entries = [
        _entry("later", 8, note="Seek the clouds.", side="right"),
        _entry("first", 3, arabic, note, end=4, start=60),
        _entry("later", 9),
        _entry("first", 3, latin, "Baca lagi.", start=1),
        _entry("later", 8, side="left"),
    ]
    before = deepcopy((book, entries))
    prepare = worker.prepare_exports
    paths = []

    def checked(notebook, directory, requested):
        assert not list(directory.iterdir())
        assert directory.stat().st_mode & 0o077 == 0
        paths.append(directory)
        BookUpdate(chapters=notebook["chapters"])
        result = prepare(notebook, directory, requested)
        report = result["validation"]
        assert report["status"] == "passed"
        assert report["content"][format_]["images"] == 0
        if storage.epubcheck_paths():
            assert report["engine"] == "EPUBCheck"
            assert sum("0 fatals / 0 errors / 0 warnings" in m for m in report["messages"]) == (2 if requested == "kepub" else 1)
        return result

    monkeypatch.setattr(worker, "prepare_exports", checked)
    data = notebook_export.export_bytes(book, entries, format_)
    assert (book, entries) == before
    assert len(paths) == 1 and not paths[0].exists()
    with ZipFile(BytesIO(data)) as archive:
        assert not any(n.endswith((".pdf", ".jpg", ".png", ".json")) for n in archive.namelist())
        assert "EPUB/fonts/NotoNaskhArabic-Regular.otf" in archive.namelist()
        text = b"".join(archive.read(n) for n in archive.namelist() if not n.endswith(".otf"))
        for value in [book["id"], "Private source description", "Unselected source text", "private-anchor", entries[0]["id"]]:
            assert value.encode() not in text
        assert (b"koboSpan" in text) == (format_ == "kepub")
        package = ET.fromstring(archive.read("EPUB/package.opf"))
        assert UUID(package.findtext(".//{*}identifier")) != UUID(book["id"])
        assert package.findtext(".//{*}title") == "Reading notes · Paper & Ink <2026>"
        assert package.findtext(".//{*}language") == language
        assert package.find(".//{*}creator") is None
        assert package.find('.//{*}meta[@property="role"]') is None
        direction = "rtl" if language == "ms-Arab" else "ltr"
        assert package.find("{*}spine").get("page-progression-direction", "ltr") == direction
        nav = ET.fromstring(archive.read("EPUB/nav.xhtml"))
        toc = nav.findall('.//{*}nav[@id="toc"]//{*}a')
        assert [(_text(a), a.get("href")) for a in toc] == [
            ("باب ٢", "chapter-1.xhtml"), ("باب ٢", "chapter-2.xhtml")]
        pages = nav.findall('.//{*}nav[@epub:type="page-list"]//{*}a', {"epub": epub.EPUB})
        assert [(_text(a), a.get("href")) for a in pages] == [
            ("3", "chapter-1.xhtml#page-3"), ("4", "chapter-1.xhtml#page-3"),
            ("8", "chapter-2.xhtml#page-8"), ("9", "chapter-2.xhtml#page-9")]
        first, later = [ET.fromstring(archive.read("EPUB/" + a.get("href"))) for a in toc]
        assert first.find(".//{*}script") is None
        quotes = first.findall(".//{*}blockquote/{*}p")
        assert [_text(p) for p in quotes] == [arabic, latin]
        assert [p.get("dir", direction) for p in quotes] == ["rtl", "ltr"]
        assert [_text(p) for p in first.findall(".//{*}p")] == [
            "Paper & Ink <2026>", "Mira Tan · Editor", arabic, *note.split("\n"), latin, "Baca lagi."]
        assert [_text(p) for p in first.findall(".//{*}h2")] == ["PDF pages 3–4", "PDF page 3"]
        assert [_text(p) for p in later.findall(".//{*}h2")] == [
            "Bookmark · PDF page 8 · right half", "Bookmark · PDF page 8 · left half", "Bookmark · PDF page 9"]
        assert [_text(p) for p in later.findall(".//{*}p")] == ["Seek the clouds."]
        assert not later.findall(".//{*}blockquote")


@pytest.mark.parametrize("format_,entries", [("both", [_entry("c", 1)]), ("epub", [])])
def test_invalid_requests_fail_before_any_packaging(monkeypatch, format_, entries):
    monkeypatch.setattr(worker, "prepare_exports", lambda *_: pytest.fail("Unexpected worker call"))
    with pytest.raises(ValueError):
        notebook_export.export_bytes(_book(), entries, format_)


def test_failed_content_check_discards_private_workspace(monkeypatch):
    book = _book()
    entries = [_entry("c", 1, "A sentence.")]
    before = deepcopy((book, entries))
    paths = []

    def mismatch(notebook, directory, path):
        paths.append(directory)
        assert path.is_file()
        raise fidelity.Mismatch("Changed passage")

    monkeypatch.setattr(fidelity, "verify", mismatch)
    with pytest.raises(ValueError, match="Changed passage"):
        notebook_export.export_bytes(book, entries, "epub")
    assert len(paths) == 1 and not paths[0].exists()
    assert (book, entries) == before


@pytest.mark.parametrize("author,expected", [
    ("Mira Tan", "Mira Tan · Compiler"), ("R. Lee", "R. Lee · Author"), ("", ""),
])
def test_attribution_requires_the_saved_name_to_match_the_detected_role(author, expected):
    book = _book()
    book["metadata"]["author"] = author
    book["metadata_detection"]["author"]["role"] = "compiler"
    assert notebook_export._source_credit(book) == expected


def test_full_notebook_keeps_the_first_and_last_passage_and_source_binding():
    book = _book()
    book["page_progression"] = "rtl"
    book["metadata"]["author"] = ""
    entries = [
        _entry("long", n, f"{n:03} " + "Rain. " * 299 + "🌙", "A line of notes" * 80)
        for n in range(300, 0, -1)
    ]
    data = notebook_export.export_bytes(book, entries, "epub")
    with ZipFile(BytesIO(data)) as archive:
        package = ET.fromstring(archive.read("EPUB/package.opf"))
        assert package.find("{*}spine").get("page-progression-direction") == "rtl"
        chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        assert [_text(p) for p in chapter.findall(".//{*}blockquote/{*}p")] == [
            entry["quote"] for entry in reversed(entries)]
        notes = [_text(p) for p in chapter.findall(".//{*}p") if _text(p) == entries[0]["note"]]
        assert len(notes) == 300


@pytest.mark.parametrize("format_", ["epub", pytest.param("kepub", marks=pytest.mark.skipif(
    not storage.tool_path("kepubify"), reason="Install kepubify to compare the KEPUB notebook"))])
def test_notebook_with_book_title_as_chapter_prints_one_title_and_distinct_quotes(format_):
    book = _book()
    entry = _entry("first", 1, "First light.", "Compare this with the final page.")
    entry["chapter_title"] = book["metadata"]["title"]
    data = notebook_export.export_bytes(book, [entry], format_)
    with ZipFile(BytesIO(data)) as archive:
        chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        body = chapter.find("{*}body")
        assert _text(body).count(entry["chapter_title"]) == 1
        assert _text(body).count("Mira Tan · Editor") == 1
        assert [_text(p) for p in chapter.findall(".//{*}blockquote/{*}p")] == [entry["quote"]]
        css = archive.read("EPUB/styles.css").decode()
        assert "border-left:" in css and "border-right:" in css
    assert "border-left:" not in epub.book_css({})
