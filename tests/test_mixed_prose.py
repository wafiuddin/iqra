"""Independent native Latin and Arabic-script paragraphs on one PDF page."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend import fidelity
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Settings
from backend.storage import tool_path
from test_illustrated_editions import compare_sheet
from test_native_rtl import typeset
from test_rtl_epub import contents, text, X


PHRASES = [
    "A short tale from the coast.",
    "هنا يفوز «عمرو» و(زيد).",
    "Ia menemukan 36 kartu pos dari Bandung.",
    "ڤراهو کچيل ميرا.",
    "Amir membeli dua biji mangga di pasar malam.",
    "ايني بوکو دان PDF 2026.",
]


def mixed_pdf(case="separate"):
    with fitz.open() as doc:
        page = doc.new_page()
        doc.set_metadata({"author": "Lisa", "title": "Coastal towns"})
        order = [3, 5, 0, 4, 1, 2] if case == "shuffled" else range(len(PHRASES))
        for i in order:
            text = PHRASES[i]
            y = 70 + 70 * i
            if case == "inline":
                if i % 2 == 0:
                    spare, _ = page.insert_htmlbox(fitz.Rect(45, y, 540, y + 55),
                                                   f'<div dir="ltr">{text} / {PHRASES[i + 1]}</div>',
                                                   css='body{font-size:16pt}', scale_low=1)
                    assert spare >= 0
            elif i % 2 == 0:
                page.insert_text((45, y + 24), "A short line." if case == "columns" else text,
                                 fontsize=17, fontname="heit" if case == "shuffled" else "helv")
            elif i == 1 and case == "missing-map":
                typeset(page, y, "قصة قلم جديد")
                assert "\ufffd" in page.get_text(flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_CID_FOR_UNKNOWN_UNICODE)
            elif i == 1 and case in ("parallel", "close"):
                typeset(page, y - (65 if case == "parallel" else 34), text)
            else:
                typeset(page, y, text)
        if case == "rotation":
            page.set_rotation(180)
        elif case == "drawing":
            page.draw_line((40, 125), (540, 125))
        elif case == "link":
            page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(45, 78, 180, 94),
                              "uri": "https://example.org/coast"})
        return doc.tobytes(deflate=True)


def convert(folder, case, **options):
    source = folder / "source.pdf"
    original = mixed_pdf(case)
    source.write_bytes(original)
    settings = Settings(cover_page=None, **options).model_dump()
    book = extract_document(str(source), str(folder / "assets"), settings)
    assert source.read_bytes() == original
    assert book["stats"]["ocr_pages"] == 0
    if settings["mode"] != "facsimile":
        assert any(w["code"] == "rtl_review" for w in book["warnings"])
    return dict(book, id=uuid4().hex, settings=settings)


def editions(book, folder):
    epub = build_epub(book, folder, folder / "coast.epub")
    paths = [epub]
    if tool_path("kepubify"):
        paths.append(build_kepub(epub, folder / "coast.kepub.epub"))
    for path in paths:
        assert validate_structure(path) == []
        fidelity.verify(book, folder, path)
        yield contents(path)


@pytest.mark.parametrize("case,options", [
    ("separate", {}), ("shuffled", {"ocr": "off"}), ("separate", {"mode": "reflow"}),
])
def test_separated_native_scripts_remain_editable(tmp_path, case, options):
    book = convert(tmp_path, case, **options)
    original = (tmp_path / "source.pdf").read_bytes()
    assert book["metadata"]["language"] == "en"
    assert book["stats"]["preserved_pages"] == 0
    assert not any(w["code"] == "complex_reflow" for w in book["warnings"])
    chapter, = book["chapters"]
    assert [b["text"] for b in chapter["blocks"]] == PHRASES
    assert all(b["type"] == "paragraph" for b in chapter["blocks"])
    if case == "shuffled":
        assert [r["text"] for b in chapter["blocks"] for r in b.get("runs", []) if r["italic"]] == PHRASES[::2]
    for documents, package, _ in editions(book, tmp_path):
        assert package.find("{*}spine").get("page-progression-direction", "ltr") == "ltr"
        rows = list(documents["EPUB/chapter-1.xhtml"].iter(X + "p"))
        assert [text(row) for row in rows] == PHRASES
        assert [row.get("dir", "ltr") for row in rows] == ["ltr", "rtl"] * 3
        if case == "shuffled":
            assert [text(node) for row in rows for node in row.iter(X + "em")] == PHRASES[::2]
    assert (tmp_path / "source.pdf").read_bytes() == original


@pytest.mark.parametrize("case", ["inline", "parallel", "close", "columns", "missing-map",
                                  "rotation", "drawing", "link", "facsimile"])
def test_unknown_order_mapping_or_artwork_retains_the_sheet(tmp_path, case):
    book = convert(tmp_path, case, mode="facsimile" if case == "facsimile" else "auto")
    assert book["stats"]["preserved_pages"] == 1
    block, = book["chapters"][0]["blocks"]
    assert block["type"] == "image"
    with fitz.open(tmp_path / "source.pdf") as pdf:
        compare_sheet(pdf[0], (tmp_path / "assets" / block["src"]).read_bytes())
    for documents, _, _ in editions(book, tmp_path):
        images = [img.get("src") for doc in documents.values() for img in doc.iter(X + "img")]
        assert images == ["images/page-1.jpg"]


def test_explicit_reflow_keeps_the_warning_for_inline_uncertainty(tmp_path):
    book = convert(tmp_path, "inline", mode="reflow")
    assert book["stats"]["preserved_pages"] == 0
    assert any(w["code"] == "complex_reflow" for w in book["warnings"])
