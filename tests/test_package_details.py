"""Reader library details and page progression survive both export formats."""
from copy import deepcopy
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from backend import epub, fidelity, storage
from backend.models import BookUpdate, Settings
from test_fidelity import changed


def publish(folder, fmt, *, title="Coastal atlas", language="en", author="", role="author",
            detected=None, direction="auto", progression=None):
    if fmt == "kepub" and not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to verify KEPUB package details")
    book = BookUpdate(
        metadata=dict(title=title, language=language, author=author),
        settings=Settings(cover_page=None, page_direction=direction),
        chapters=[dict(id="c1", source_page=1, title="At sea", blocks=[
            dict(id="p1", type="paragraph", source_page=1, text="The waves came in.")])],
    ).model_dump(exclude_none=True)
    credit = {"value": author if detected is None else detected, "role": role}
    book.update(id=uuid4().hex, metadata_detection={"author": credit}, page_progression=progression)
    path = epub.build_epub(book, folder, folder / "atlas.epub")
    if fmt == "kepub":
        path = epub.build_kepub(path, folder / "atlas.kepub.epub")
    return book, folder, path


@pytest.fixture(scope="module", params=["epub", "kepub"])
def jawi(request, tmp_path_factory):
    return publish(tmp_path_factory.mktemp("jawi"), request.param, title="روضة الغيوم", language="ms-Arab",
                   author="سالم & نور", role="editor", direction="ltr", progression="rtl")


def reject(book, folder, path):
    with pytest.raises(fidelity.Mismatch) as error:
        fidelity.verify(book, folder, path)
    assert all(s not in str(error.value) for s in ("سالم", "روضة", "Coastal atlas", "Nina", str(folder)))


def test_jawi_editor_and_manual_left_to_right_override_survive(jawi):
    book, folder, path = jawi
    fidelity.verify(book, folder, path)
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("EPUB/package.opf"))
        assert root.get("dir") == "rtl" and root.find("{*}spine").get("page-progression-direction") == "ltr"
        assert root.findtext('{*}metadata/{*}meta[@property="role"]') == "edt"


@pytest.mark.parametrize("before,after", [
    ("روضة الغيوم", "روضة البحر"),
    ("سالم &amp; نور", "سالم"),
    ('<dc:creator id="creator" dir="rtl">سالم &amp; نور</dc:creator>',
     '<dc:creator id="creator" dir="rtl">سالم &amp; نور</dc:creator><dc:creator>Nina</dc:creator>'),
    ('<dc:language>ms-Arab</dc:language>', '<dc:language>ms</dc:language>'),
    ('xml:lang="ms-Arab"', 'xml:lang="en"'),
    ('>edt</meta>', '>aut</meta>'),
    ('refines="#creator"', 'refines="#book-id"'),
    ('page-progression-direction="ltr"', 'page-progression-direction="rtl"'),
    (' page-progression-direction="ltr"', ''),
    ('xml:lang="ms-Arab" dir="rtl"', 'xml:lang="ms-Arab" dir="ltr"'),
    ('<dc:creator id="creator" dir="rtl"', '<dc:creator id="creator" dir="ltr"'),
], ids=["title", "credit", "extra-credit", "language", "package-language", "role", "wrong-role-owner",
        "turn-direction", "lost-override", "binding-language", "name-direction"])
def test_a_valid_package_can_misrepresent_the_saved_book(jawi, before, after):
    book, folder, path = jawi
    reject(book, folder, changed(path, "EPUB/package.opf", before.encode(), after.encode()))


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_empty_or_absent_credit_and_legacy_language_default(tmp_path, fmt):
    book, folder, path = publish(tmp_path, fmt, role="editor", detected="Nina")
    fidelity.verify(book, folder, path)
    for key in ("language", "author"):
        del book["metadata"][key]
    fidelity.verify(book, folder, path)
    altered = changed(path, "EPUB/package.opf", b"</metadata>", b"<dc:creator>Nina</dc:creator></metadata>")
    reject(book, folder, altered)


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
@pytest.mark.parametrize("options,role", [
    (dict(language="ms", direction="rtl", progression="ltr", role="compiler"), "com"),
    (dict(language="ar", role="editor", detected="Saved editor"), "aut"),
    (dict(language="en", progression="rtl"), "aut"),
])
def test_manual_direction_automatic_source_turns_and_changed_credit(tmp_path, fmt, options, role):
    book, folder, path = publish(tmp_path, fmt, author='Nina & Nur "Ani"', **options)
    fidelity.verify(book, folder, path)
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("EPUB/package.opf"))
        assert root.findtext('{*}metadata/{*}meta[@property="role"]') == role
        assert root.find("{*}spine").get("page-progression-direction") == "rtl"
    altered = changed(path, "EPUB/package.opf", b' page-progression-direction="rtl"', b'')
    reject(book, folder, altered)
    edited = deepcopy(book)
    edited["metadata"]["author"] = ""
    reject(edited, folder, path)
