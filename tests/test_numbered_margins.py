"""Printed page numbers attached to running titles can swallow the next page."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend.extract import _native_lines, extract_document
from backend.models import Settings
from backend.numbered_margins import mark_numbered_margins
from test_mixed_prose import editions
from test_rtl_epub import text, X


TITLE = "THE MIDNIGHT FERRIES"
LEAD = "For days we followed the lanterns through the"
END = "We reached the old lighthouse before dark."


def start(n):
    return ("We entered the " if n == 1 else "") + f"narrow channel at sunrise on day {n}."


def middle(n):
    return f"The birds flew out across the quay as we counted {n + 1} boats."


def expected():
    result = [start(1), middle(1)]
    for n in range(2, 7):
        result.extend([LEAD + " " + start(n), middle(n)])
    return [*result, END]


def label(case, n):
    head = {"year": "SEA LEVEL OBSERVATIONS", "author": "Mira Tan",
            "prose": "The tide rose on day", "list": "EXERCISE NUMBER"}.get(case, TITLE)
    value = {"year": n + 1930, "irregular": 2 * n, "offset": n + 40}.get(case, n)
    if case == "exception" and n == 3:
        value = 87
    gap = {"single": " ", "pipe": " | "}.get(case, "      ")
    leading = case in ("mirror", "anonymous", "author", "header", "offset") and not n % 2
    return f"{value}{gap}{head}" if leading else f"{head}{gap}{value}"


def margin_pdf(case="mirror"):
    with fitz.open() as doc:
        if case != "anonymous":
            title = "Sea Level Observations" if case == "year" else TITLE.title()
            doc.set_metadata({"title": title, "author": "Mira Tan"})
        for n in range(1, 7):
            page = doc.new_page()
            page.insert_text((55, 72), start(n), fontsize=12)
            page.insert_text((55, 158), middle(n), fontsize=12)
            page.insert_text((55, 692), LEAD if n < 6 else END, fontsize=12)
            if case == "nearby":
                page.insert_text((55, 771), f"See also the maps on sheet {n}.", fontsize=11)
            if case == "clean":
                continue
            x = 365 if n % 2 and case in ("mirror", "anonymous", "author", "header", "offset") else 55
            y = {"header": 33, "body": 580}.get(case, 790)
            size = {"large": 18, "body-font": 12, "author": 10}.get(case, 11)
            page.insert_text((x, y), label(case, n), fontsize=size)
            if case in ("linked-title", "linked-body"):
                baseline = y if case == "linked-title" else 158
                page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(55, baseline - 13, 210, baseline + 3),
                                  "uri": "https://example.org/harbour"})
        return doc.tobytes(deflate=True)


def convert(folder, case, **options):
    source = folder / "harbour.pdf"
    original = margin_pdf(case)
    source.write_bytes(original)
    with fitz.open(source) as pdf:
        for n, page in enumerate(pdf, start=1):
            rows = page.get_text().splitlines()
            assert start(n) in rows and middle(n) in rows
            if case != "clean":
                assert label(case, n) in rows
    settings = Settings(cover_page=None, **options).model_dump()
    book = extract_document(str(source), str(folder / "assets"), settings)
    assert source.read_bytes() == original
    assert book["stats"]["ocr_pages"] == book["stats"]["preserved_pages"] == 0
    return dict(book, settings=settings, id=uuid4().hex)


@pytest.mark.parametrize("case", ["mirror", "anonymous", "header", "offset", "single", "author",
                                  "linked-body", "pipe", "clean"])
def test_print_folios_do_not_interrupt_a_page_turn(tmp_path, case):
    book = convert(tmp_path, case)
    chapter, = book["chapters"]
    assert [b["text"] for b in chapter["blocks"]] == expected()
    assert [(b["source_page"], b["source_end_page"]) for b in chapter["blocks"]
            if "source_end_page" in b] == [(n, n + 1) for n in range(1, 6)]
    removed = [w["pages"] for w in book["warnings"] if w["code"] == "headers_removed"]
    assert removed == ([] if case == "clean" else [[1, 2, 3, 4, 5, 6]])
    original = (tmp_path / "harbour.pdf").read_bytes()
    for documents, _, _ in editions(book, tmp_path):
        rows = list(documents["EPUB/chapter-1.xhtml"].iter(X + "p"))
        assert [text(row) for row in rows] == expected()
        assert [i for i, row in enumerate(rows) if any(r.get("role") == "doc-pagebreak"
                                                      for r in row.iter())] == [0, 3, 5, 7, 9, 11]
    assert (tmp_path / "harbour.pdf").read_bytes() == original


@pytest.mark.parametrize("case,options", [
    ("year", {}), ("irregular", {}), ("body-font", {}), ("large", {}),
    ("body", {}), ("nearby", {}), ("list", {}), ("prose", {}), ("linked-title", {}),
    ("mirror", {"remove_headers": False}), ("mirror", {"end_page": 2}),
])
def test_plausible_content_and_disabled_cleanup_keep_the_actual_words(tmp_path, case, options):
    book = convert(tmp_path, case, **options)
    rows = [b["text"] for chapter in book["chapters"] for b in chapter["blocks"]]
    content = " ".join(" ".join(rows).split())
    for n in range(1, options.get("end_page", 6) + 1):
        assert " ".join(label(case, n).split()) in content
        assert middle(n) in content
    assert not any(w["code"] == "headers_removed" for w in book["warnings"])


def test_an_exception_never_inherits_a_nearby_sequence(tmp_path):
    book = convert(tmp_path, "exception")
    rows = [b["text"] for chapter in book["chapters"] for b in chapter["blocks"]]
    content = " ".join(" ".join(rows).split())
    assert content.count(TITLE) == 1
    assert TITLE + " 87" in content
    assert [w["pages"] for w in book["warnings"] if w["code"] == "headers_removed"] == [[1, 2, 4, 5, 6]]


@pytest.mark.parametrize("flag", [None, "scan", "ocr", "page_image", "layered",
                                  "index_heading", "contents_heading", "illustrated"])
def test_only_native_unstructured_prose_can_supply_proof(flag):
    with fitz.open(stream=margin_pdf(), filetype="pdf") as pdf:
        pages = []
        for page in pdf:
            info = dict(number=page.number + 1, height=page.rect.height, width=page.rect.width,
                        lines=_native_lines(page, fitz.TEXTFLAGS_DICT), scan=False, ocr=False,
                        page_image=False, layered=False, index_heading=False, contents_heading=False,
                        illustrated=False)
            if flag:
                info[flag] = True
            pages.append(info)
        mark_numbered_margins(pages, 12, pdf.metadata)
    labels = [r["text"] for p in pages for r in p["lines"] if r.get("_numbered_margin")]
    assert labels == ([] if flag else [label("mirror", n) for n in range(1, 7)])
