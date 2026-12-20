"""A chapter can retain every word and lose its meaning on the e-reader."""
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import pytest

from backend import epub, fidelity, storage
from backend.models import BookUpdate
from test_fidelity import changed, png, rejected
from test_mixed_prose import PHRASES, convert


def publish(folder, fmt, language):
    book = convert(folder, "shuffled", ocr="off")
    assert [b["text"] for b in book["chapters"][0]["blocks"]] == PHRASES
    book["metadata"]["language"] = language
    (folder / "assets/map.png").write_bytes(png("navy"))
    # The editor adds an appendix with both reading directions.
    blocks = [
        dict(type="heading", text="Postcards", level=3),
        dict(type="quote", text="At last, the sea!"),
        dict(type="list-item", text="بوکو"),
        dict(type="toc-entry", text="First port", page_label="iv", target_page=1),
        dict(type="toc-entry", text="ڤلبوهن", page_label="12"),
        dict(type="index-entry", text="Tides, 41"),
        dict(type="index-entry", text="ڤلبوهن 42"),
        dict(type="footnote", text="An unlinked note."),
        dict(type="image", src="map.png", text="ڤلبوهن"),
    ]
    book["chapters"].append(dict(id="edits", title="Postcards", source_page=2, blocks=[
        dict(b, source_page=2, id=f"extra-{i}") for i, b in enumerate(blocks)]))
    book["chapters"] = BookUpdate(chapters=book["chapters"]).model_dump(exclude_none=True)["chapters"]
    path = epub.build_epub(book, folder, folder / "coast.epub")
    if fmt == "kepub":
        path = epub.build_kepub(path, folder / "coast.kepub.epub")
    return book, folder, path


@pytest.fixture(scope="module", params=["epub", "kepub"])
def fmt(request):
    if request.param == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to test exported block directions")
    return request.param


@pytest.fixture(scope="module", params=["en", "ms-Arab"])
def coast(request, fmt, tmp_path_factory):
    return publish(tmp_path_factory.mktemp("coast"), fmt, request.param)


def test_mixed_print_and_edited_appendix(coast):
    book, folder, path = coast
    fidelity.verify(book, folder, path)
    with ZipFile(path) as archive:
        chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        assert [p.get("dir", "ltr") for p in chapter.findall(".//{*}p")] == ["ltr", "rtl"] * 3
        appendix = ET.fromstring(archive.read("EPUB/chapter-2.xhtml"))
        assert appendix.find(".//{*}h3") is not None
        assert appendix.find(".//{*}blockquote/{*}p") is not None
        assert appendix.find(".//{*}ul/{*}li").get("dir") == "rtl"
        assert appendix.find(".//{*}figcaption").get("dir") == "rtl"
    if book["metadata"]["language"] == "ms-Arab":
        inherited = changed(path, "EPUB/chapter-2.xhtml", b'<blockquote><p dir="ltr">',
                            b'<blockquote dir="ltr"><p>')
        fidelity.verify(book, folder, inherited)


def change_tag(data, tag, replacement):
    return data.replace(b"<" + tag, b"<" + replacement, 1).replace(b"</" + tag + b">", b"</" + replacement + b">", 1)


def flip_first_latin_label(data, field, rtl):
    old = b'class="' + field + b'"'
    marked = old + b' dir="ltr"'
    return data.replace(marked if rtl else old, old + b' dir="rtl"', 1)


@pytest.mark.parametrize("chapter,case", [
    (1, "language"), (1, "root-dir"), (1, "generated-title"), (1, "paragraph"),
    (2, "heading-level"), (2, "quotation"), (2, "bullets"), (2, "contents-list"),
    (2, "unlinked-note"), (2, "title-dir"), (2, "roman-dir"), (2, "number-dir"),
    (2, "index-dir"), (2, "caption-dir"),
])
def test_correct_words_with_wrong_structure_or_direction(coast, chapter, case):
    book, folder, path = coast
    member = f"EPUB/chapter-{chapter}.xhtml"
    with ZipFile(path) as archive:
        data = archive.read(member)
    language = book["metadata"]["language"]
    rtl = language == "ms-Arab"
    tags = {"generated-title": (b"h1", b"h2"), "heading-level": (b"h3", b"h2"),
            "quotation": (b"blockquote", b"div"), "bullets": (b"ul", b"ol"),
            "contents-list": (b"ol", b"ul")}
    if case in tags:
        modified = change_tag(data, *tags[case])
    elif case == "language":
        modified = data.replace(b'lang="' + language.encode() + b'"', b'lang="id"')
    elif case == "root-dir":
        modified = (data.replace(b' dir="rtl"', b' dir="ltr"', 1) if rtl
                    else data.replace(b'<html ', b'<html dir="rtl" ', 1))
    elif case == "paragraph":
        modified = data.replace(b'<p dir="rtl">', b'<p dir="ltr">', 1)
    elif case == "unlinked-note":
        modified = data.replace(b'<aside class="footnote">', b'<aside class="sidebar">')
    elif case in ("title-dir", "roman-dir"):
        modified = flip_first_latin_label(data, b"toc-title" if case == "title-dir" else b"toc-page", rtl)
    elif case == "number-dir":
        modified = data.replace(b'class="toc-page" dir="rtl"', b'class="toc-page" dir="ltr"')
    elif case == "index-dir":
        modified = (data.replace(b'<span dir="ltr">', b'<span dir="rtl">', 1) if rtl
                    else data.replace(b'class="index-entry"', b'class="index-entry" dir="rtl"', 1))
    else:
        modified = data.replace(b'<figcaption dir="rtl">', b'<figcaption dir="ltr">')
    assert "".join(ET.fromstring(modified).itertext()) == "".join(ET.fromstring(data).itertext())
    rejected(book, folder, changed(path, member, data, modified))
