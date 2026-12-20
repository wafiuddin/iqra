"""Oleh is both a personal name and a Malay or Indonesian credit label."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend import metadata
from backend.extract import extract_document
from backend.models import Settings
from test_mixed_prose import editions


TITLE = "A Journey Home"


def name_pdf(lines=("By Oleh Koval",), language="en"):
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((55, 150), TITLE, fontsize=28)
        for i, line in enumerate(lines):
            page.insert_text((55, 228 + 26 * i), line, fontsize=15)
        if language:
            doc.xref_set_key(doc.pdf_catalog(), "Lang", f"({language})")
        return doc.tobytes(deflate=True)


def detect(lines, language):
    with fitz.open(stream=name_pdf(lines, language), filetype="pdf") as doc:
        result = metadata.detect_document_metadata(doc, {"ocr": "off"}, source_name="coast.pdf")
    assert result["title"]["value"] == TITLE
    return result["author"]


@pytest.mark.parametrize("lines,role", [
    (["By Oleh Koval"], None), (["Written by Oleh Koval"], None),
    (["By", "Oleh Koval"], None), (["Author: Oleh Koval"], None),
    (["Edited by Oleh Koval"], "editor"), (["Edited by", "Oleh Koval"], "editor"),
    (["Compiled by", "Oleh Koval"], "compiler"),
])
def test_english_label_supplies_the_role_even_without_a_language(lines, role):
    author = detect(lines, None)
    assert author["value"] == "Oleh Koval"
    assert author["confidence"] == "high"
    assert author.get("role") == role
    assert author["evidence"] == " ".join(lines)


@pytest.mark.parametrize("language", ["en", "en-GB", "uk", "uk-Latn"])
def test_bare_name_uses_position_and_language_evidence(language):
    author = detect(["Oleh Koval"], language)
    assert author["value"] == author["evidence"] == "Oleh Koval"
    assert author["confidence"] == "low"


@pytest.mark.parametrize("language", ["ms", "id", None])
@pytest.mark.parametrize("name", ["Ayu", "Mira Tan"])
def test_unmarked_and_local_titles_still_accept_oleh_with_one_or_more_names(language, name):
    author = detect(["Oleh " + name], language)
    assert author["value"] == name and author["confidence"] == "high"


@pytest.mark.parametrize("line,name", [
    ("Oleh: Ayu", "Ayu"), ("Ditulis oleh Ayu", "Ayu"),
    ("Oleh Mira Tan", "Mira Tan"), ("Oleh Sebab Itu", ""),
    ("Oleh Kerana Hujan", ""), ("Oleh sebab", ""), ("By Oleh Sebab Itu", ""),
])
def test_an_english_tag_alone_cannot_rewrite_a_clear_local_credit_or_prose(line, name):
    assert detect([line], "en")["value"] == name


def test_spelling_and_role_reach_both_downloads(tmp_path):
    source = tmp_path / "coast.pdf"
    original = name_pdf()
    source.write_bytes(original)
    settings = Settings(cover_page=None, ocr="off").model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings)
    assert result["metadata"]["author"] == "Oleh Koval"
    assert result["metadata_detection"]["author"]["evidence"] == "By Oleh Koval"
    assert [b["text"] for c in result["chapters"] for b in c["blocks"]] == [TITLE, "By Oleh Koval"]
    for _, package, _ in editions(dict(result, id=uuid4().hex, settings=settings), tmp_path):
        assert package.find(".//{*}creator").text == "Oleh Koval"
        assert package.find('.//{*}meta[@property="role"]').text == "aut"
    assert source.read_bytes() == original
