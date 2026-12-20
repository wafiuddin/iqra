"""Oleh is both a personal name and a Malay or Indonesian credit label."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend import metadata, storage
from backend.extract import extract_document
from backend.models import Settings
from test_api import client, wait_book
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
    assert "ambiguous_name" not in author


@pytest.mark.parametrize("language", ["en", "en-GB", "uk", "uk-Latn"])
def test_bare_name_uses_position_and_language_evidence(language):
    author = detect(["Oleh Koval"], language)
    assert author["value"] == author["evidence"] == "Oleh Koval"
    assert author["confidence"] == "low"
    assert "ambiguous_name" not in author


@pytest.mark.parametrize("language", ["ms", "id", None])
@pytest.mark.parametrize("name", ["Ayu", "Mira Tan"])
def test_unmarked_and_local_titles_still_accept_oleh_with_one_or_more_names(language, name):
    author = detect(["Oleh " + name], language)
    assert author["value"] == name and author["confidence"] == "high"
    assert bool(author.get("ambiguous_name")) == (language is None and name == "Ayu")


@pytest.mark.parametrize("language", [None, "und"])
@pytest.mark.parametrize("line", ["Oleh Koval", "OLEH KOVAL"])
def test_a_missing_language_keeps_both_possible_readings(language, line):
    assert detect([line], language) == {
        "value": line.split()[1], "source": "page_text", "confidence": "high", "page": 1,
        "evidence": line, "ambiguous_name": True,
    }


@pytest.mark.parametrize("lines", [
    ["Oleh", "Koval"], ["Oleh: Koval"], ["oleh Koval"], ["Oleh Mira Tan"], ["Ditulis oleh Koval"],
    ["Oleh Sebab"], ["Terjemahan", "Oleh Koval"],
])
def test_line_breaks_explicit_labels_longer_credits_and_prose_do_not_offer_a_second_name(lines):
    assert "ambiguous_name" not in detect(lines, None)


@pytest.mark.parametrize("lines", [
    ["Penulis: Oleh Koval"], ["Pengarang", "Oleh Koval"], ["Ditulis oleh Oleh Koval"],
])
@pytest.mark.parametrize("language", [None, "ms", "id", "en"])
def test_local_label_identifies_a_person_whose_name_begins_with_oleh(lines, language):
    author = detect(lines, language)
    assert author["value"] == "Oleh Koval"
    assert author["evidence"] == " ".join(lines)
    assert "ambiguous_name" not in author


def test_ocr_reports_scan_confidence_separately_from_name_ambiguity():
    if storage.resolve_ocr_language("eng") != "eng":
        pytest.skip("Install English OCR data for the scanned byline")
    original = name_pdf(["Oleh Koval"], None)
    with fitz.open(stream=original, filetype="pdf") as source, fitz.open() as scan:
        page = scan.new_page()
        page.insert_image(page.rect, pixmap=source[0].get_pixmap(dpi=180))
        assert not metadata.detect_document_metadata(scan, {"ocr": "off"})["author"]["value"]
        result = metadata.detect_document_metadata(scan, {"ocr_language": "eng"})
    assert result["author"] == {
        "value": "Koval", "source": "ocr", "confidence": "medium", "page": 1,
        "evidence": "Oleh Koval", "ambiguous_name": True,
    }


def test_a_portable_copy_retains_evidence_and_the_readers_manual_credit(client):
    original = name_pdf(["Oleh Koval"], None)
    upload = client.post("/api/books", files={"file": ("coast.pdf", original)},
                         data={"settings": '{"cover_page": null, "ocr": "off"}'}).raise_for_status()
    book = wait_book(client, upload.json()["id"])
    url = "/api/books/" + book["id"]
    assert book["metadata_detection"]["author"]["ambiguous_name"] is True
    saved = dict(book["metadata"], author="Reader's own credit")
    client.put(url, json={"metadata": saved}).raise_for_status()
    archive = client.get(url + "/backup").raise_for_status().content
    restored = client.post("/api/restore", files={"file": ("coast.iqra.zip", archive)}).raise_for_status().json()
    assert restored["metadata"] == saved and restored["metadata_edited"] is True
    assert restored["metadata_detection"]["author"] == book["metadata_detection"]["author"]
    assert restored["chapters"] == book["chapters"]
    assert client.get("/api/books/" + restored["id"] + "/source").content == original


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
