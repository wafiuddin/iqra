"""Content can disappear from a valid EPUB without breaking a single link."""
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from PIL import Image
import pytest

from backend import fidelity, storage
from backend.epub import build_epub, build_kepub, validate_structure
from backend.models import BookUpdate, Settings


def png(color):
    output = BytesIO()
    Image.new("RGB", (180, 90), color).save(output, "PNG")
    return output.getvalue()


@pytest.fixture
def journal(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "table-2.png").write_bytes(png("navy"))
    chapters = [
        # The exporter inserts an h1. It isn't a saved reading block.
        dict(id="contents", source_page=1, title="Solstice contents", blocks=[
            dict(id="row", type="toc-entry", source_page=1, text="Mariners", target_page=2, page_label="xviii"),
        ]),
        dict(id="journey", source_page=2, title="Mariners", blocks=[
            dict(id="title", type="heading", source_page=2, level=1, text="Mariners"),
            dict(id="log", type="paragraph", source_page=2, text="Land & sea!7", runs=[
                dict(text="Land & "), dict(text="sea!", bold=True),
                dict(text="7", superscript=True, note_id="note-2-7")]),
            dict(id="dawn", type="paragraph", source_page=2, text="Dawn tide."),
            dict(id="dusk", type="paragraph", source_page=2, text="Dusk tide."),
            dict(id="grid", type="image", source_page=2, src="table-2.png", alt="Tidal levels",
                 text="Table 1. Tide heights.", runs=[dict(text="Table 1. Tide heights.", italic=True)]),
            dict(id="summary", type="quote", source_page=2, text="Bulan\u00a0& بُولَن", runs=[dict(text="Stale")]),
            # The same file is referenced twice in the reading order.
            dict(id="again", type="image", source_page=2, src="table-2.png", alt="Reprint"),
            # A nonnumeric start gains a synthetic return arrow.
            dict(id="note-2-7", type="footnote", source_page=2, text="Recorded offshore."),
        ]),
    ]
    book = BookUpdate(chapters=chapters, settings=Settings(cover_page=None),
                      metadata=dict(title="Solstice diary")).model_dump(exclude_none=True)
    book.update(id=uuid4().hex, filename="Solstice.pdf")
    return book, build_epub(book, tmp_path, tmp_path / "Solstice.epub")


def changed(original, member, before, after):
    """Repackage one change with valid CRCs, preserving all other entries."""
    dest = original.with_name("Solstice-edited-" + original.name)
    with ZipFile(original) as source, ZipFile(dest, "w") as output:
        assert member in source.namelist()
        for info in source.infolist():
            data = source.read(info)
            if info.filename == member:
                assert before != after and data.count(before) == 1
                data = data.replace(before, after)
            output.writestr(info, data)
    assert validate_structure(dest) == []
    return dest


def rejected(book, folder, archive):
    with pytest.raises(ValueError) as error:
        fidelity.verify(book, folder, archive)
    message = str(error.value)
    assert message.strip()
    for detail in (str(folder), "Solstice", "Mariners", "sea!", "sea?", "Dawn tide", "Tide heights", "Tidal levels"):
        assert detail not in message


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_valid_books_and_edited_inline_punctuation(journal, tmp_path, fmt):
    book, path = journal
    if fmt == "kepub":
        if not storage.tool_path("kepubify"):
            pytest.skip("Install kepubify to verify reading-position spans")
        path = build_kepub(path, tmp_path / "Solstice.kepub.epub")
    counts = fidelity.verify(book, tmp_path, path)
    assert counts["blocks"] == 9
    assert counts["images"] == 2
    damaged = changed(path, "EPUB/chapter-2.xhtml", b"sea!", b"sea?")
    rejected(book, tmp_path, damaged)


DAWN = b"<p>Dawn tide.</p>"
DUSK = b"<p>Dusk tide.</p>"
ROW = b'<figure><img src="images/table-2.png" alt="Reprint"/></figure>'
FIRST = b'<itemref idref="chapter-1"/>'
SECOND = b'<itemref idref="chapter-2"/>'


@pytest.mark.parametrize("member, before, after", [
    pytest.param("chapter-2.xhtml", DAWN + DUSK, DUSK + DAWN, id="paragraph-order"),
    pytest.param("chapter-2.xhtml", DAWN, DAWN + DAWN, id="duplicated-paragraph"),
    pytest.param("package.opf", SECOND, b"", id="unreachable-chapter"),
    pytest.param("package.opf", FIRST + SECOND, SECOND + FIRST, id="spine-order"),
    pytest.param("chapter-2.xhtml", ROW, b"", id="missing-image-occurrence"),
    pytest.param("chapter-2.xhtml", b'alt="Tidal levels"', b'alt=""', id="empty-alt-description"),
    pytest.param("images/table-2.png", png("navy"), png("green"), id="different-valid-png"),
    pytest.param("chapter-2.xhtml", b"Tide heights.", b"Tide times.", id="table-caption"),
    pytest.param("chapter-1.xhtml", b"xviii", b"xvii", id="printed-page-label"),
])
def test_valid_structure_does_not_guarantee_saved_content(journal, tmp_path, member, before, after):
    book, path = journal
    rejected(book, tmp_path, changed(path, "EPUB/" + member, before, after))


@pytest.mark.parametrize("source", ["pdf", "upload"])
def test_rtl_spread_and_cover_count_only_saved_sheets(tmp_path, source):
    assets = tmp_path / "assets"
    assets.mkdir()
    Image.new("RGB", (120, 160), "red").save(assets / "page-1.jpg")
    Image.new("RGB", (120, 160), "red" if source == "pdf" else "green").save(assets / "cover.jpg")
    (assets / "page-2-left.png").write_bytes(png("navy"))
    (assets / "page-2-right.png").write_bytes(png("yellow"))
    blocks = [dict(type="image", id=str(i), src=name, source_page=page, text="")
              for i, (page, name) in enumerate([(1, "page-1.jpg"), (2, "page-2-left.png"), (2, "page-2-right.png")])]
    book = dict(id=uuid4().hex, metadata=dict(title="Solstice"), cover=dict(source=source),
                settings=Settings(page_direction="rtl").model_dump(), page_progression="ltr",
                chapters=[dict(title="Maps", source_page=1, blocks=blocks)])
    archive = build_epub(book, tmp_path, tmp_path / "spread.epub")
    counts = fidelity.verify(book, tmp_path, archive)
    assert counts["blocks"] == counts["images"] == 3
