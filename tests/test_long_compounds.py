"""Require the full spelling of a compound with more than one hyphen."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend.extract import extract_document
from backend.models import Settings
from backend.word_wrap import join_runs, printed_compounds
from test_mixed_prose import editions
from test_rtl_epub import text, X


COMPOUND = "state-of-the-art"
EXPECTED = "A state-of-the-art sensor fits the state-of-the-art engine."


def lines(cut, proof):
    parts = COMPOUND.split("-")
    return (f"A {proof} sensor fits the " + "-".join(parts[:cut]) + "-",
            "-".join(parts[cut:]) + " engine.")


def compound_pdf(cut=2, across=True, proof=COMPOUND):
    first, last = lines(cut, proof)
    with fitz.open() as doc:
        page = doc.new_page()
        doc.set_metadata({"title": "New engines", "author": "Lina"})
        page.insert_text((55, 690 if across else 140), first, fontsize=12)
        if across:
            page = doc.new_page()
        page.insert_text((55, 72 if across else 158), last, fontsize=12, fontname="heit")
        return doc.tobytes(deflate=True)


@pytest.mark.parametrize("cut", [1, 2, 3])
@pytest.mark.parametrize("across", [False, True], ids=["line", "page"])
def test_all_three_breaks_keep_the_whole_printed_word(tmp_path, cut, across):
    check_book(tmp_path, cut, across, COMPOUND, True, EXPECTED)


@pytest.mark.parametrize("proof,enabled,joined", [
    ("State-Of-The-Art", True, COMPOUND),
    ("state-of-the-art and stateoftheart", True, "state-ofthe-art"),
    ("state-of-the-art and state-ofthe-art", True, "state-ofthe-art"),
    ("state-of-the-artistic", True, "state-ofthe-art"),
    ("of-the", True, "state-ofthe-art"),
    ("state-of-the-art", False, "state-of- the-art"),
])
def test_evidence_must_cover_the_entire_token(tmp_path, proof, enabled, joined):
    check_book(tmp_path, 2, True, proof, enabled, f"A {proof} sensor fits the {joined} engine.")


def check_book(folder, cut, across, proof, enabled, expected):
    source = folder / "source.pdf"
    original = compound_pdf(cut, across, proof)
    source.write_bytes(original)
    first, last = lines(cut, proof)
    with fitz.open(source) as pdf:
        assert [row for page in pdf for row in page.get_text().splitlines()] == [first, last]
    settings = Settings(cover_page=None, dehyphenate=enabled).model_dump()
    report = extract_document(str(source), str(folder / "assets"), settings)
    assert "_compounds" not in settings
    assert not report["stats"]["ocr_pages"] and not report["stats"]["preserved_pages"]
    chapter, = report["chapters"]
    paragraph, = chapter["blocks"]
    assert paragraph["text"] == "".join(r["text"] for r in paragraph["runs"]) == expected
    assert [r["text"] for r in paragraph["runs"] if r["italic"]] == [last]
    assert paragraph["source_page"] == 1
    assert paragraph.get("source_end_page", 1) == (2 if across else 1)
    book = dict(report, id=uuid4().hex, settings=settings)
    for documents, _, _ in editions(book, folder):
        row, = documents["EPUB/chapter-1.xhtml"].iter(X + "p")
        assert text(row) == expected
        assert [text(r) for r in row.iter(X + "em")] == [last]
        assert [r.get("id") for r in row.iter() if r.get("role") == "doc-pagebreak"] == ["page-1"]
    assert source.read_bytes() == original


def test_full_word_evidence_never_teaches_a_fragment_or_an_ocr_guess():
    pages = [
        {"ocr": True, "lines": [{"text": "over-the-counter motherinlaw"}]},
        {"ocr": False, "lines": [{"text": "mother-in-law, tête-à-tête"},
                                 {"text": "hand-in-hand", "_ocr": True}]},
    ]
    evidence = printed_compounds(pages, multipart=True)
    assert evidence == {("mother", "in-law"), ("mother-in", "law"),
                        ("tête", "à-tête"), ("tête-à", "tête")}
    assert join_runs([{"text": "mother-"}], [{"text": "in"}], True, compounds=evidence) == [{"text": "motherin"}]
    assert join_runs([{"text": "over-"}], [{"text": "the-counter"}], True, compounds=evidence) == [{"text": "overthe-counter"}]
    assert join_runs([{"text": "on-off-"}], [{"text": "on-off"}], True, compounds=evidence) == [{"text": "on-offon-off"}]


@pytest.mark.parametrize("end,expected", [(1, "state-ofthe-art"), (2, COMPOUND)])
def test_only_the_selected_pages_contribute_spelling_evidence(tmp_path, end, expected):
    source = tmp_path / "selected.pdf"
    with fitz.open(stream=compound_pdf(across=False, proof="quiet"), filetype="pdf") as pdf:
        pdf.new_page().insert_text((55, 140), "We built a state-of-the-art engine.", fontsize=12)
        pdf.save(source)
    settings = Settings(cover_page=None, end_page=end).model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings)
    assert result["chapters"][0]["blocks"][0]["text"] == f"A quiet sensor fits the {expected} engine."
