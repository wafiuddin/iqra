"""Legacy retry evidence is local, tentative and never a reimport."""
import io
import json
import zipfile
import xml.etree.ElementTree as ET

import pymupdf
import pytest

from backend import page_retry, storage
from backend.retry_boundaries import compare_boundaries
from test_api import client, wait_book


def test_older_edited_book_retries_only_one_of_a_hundred_pages(client, monkeypatch):
    with pymupdf.open() as pdf:
        for n in range(1, 101):
            page = pdf.new_page()
            if n == 79:
                page.insert_text((50, 752), "In the evening a few lanterns drifted slowly across the")
            elif n == 80:
                page.insert_text((50, 100), "narrow inlet to the waiting boats.")
            else:
                page.insert_text((50, 200), f"Journal entry {n} describes the boats in the bay.")
        data = pdf.tobytes()
    upload = client.post("/api/books", files={"file": ("bay.pdf", data)},
                         data={"settings": json.dumps({"cover_page": None})})
    book = wait_book(client, upload.raise_for_status().json()["id"])
    url = "/api/books/" + book["id"]
    retry = url + "/page-retry"

    # Simulate an imported project that predates both revision identifiers and
    # source_end_page. Keep a real saved edit with formatting and a return link.
    assert any(b.get("source_end_page") == 80 for b in page_retry.blocks(book))
    book.pop("source_spans")
    book.pop("extraction_revision")
    for b in page_retry.blocks(book):
        b.pop("source_end_page", None)
        if b["source_page"] == 49:
            b.update(text="Corrected harbour log.1", runs=[
                {"text": "Corrected harbour log.", "italic": True},
                {"text": "1", "superscript": True, "note_id": "note-49-1"},
            ])
    book["chapters"][0]["blocks"].append(dict(type="footnote", source_page=49, id="note-49-1",
                                              text="1 Recorded in the winter."))
    storage.save_book(book)
    book = client.put(url, json={"chapters": book["chapters"]}).raise_for_status().json()
    client.post(url + "/export", json={"format": "both" if storage.tool_path("kepubify") else "epub"}).raise_for_status()
    book = wait_book(client, book["id"])
    original = {fmt: client.get(link).content for fmt, link in book["exports"].items()}
    calls = []
    real_read = page_retry._read_range

    def capture(saved, directory, settings):
        calls.append((settings["start_page"], settings["end_page"]))
        return real_read(saved, directory, settings)

    monkeypatch.setattr(page_retry, "_read_range", capture)
    opts = dict(mode="facsimile", page=50, updated_at=book["updated_at"])
    proposal = client.post(retry, json=opts).raise_for_status().json()
    assert calls == [(42, 58), (50, 50)]
    assert proposal["reconstructed"] and proposal["pages"] == [50]
    assert proposal["uncertain_pages"] == [49]
    assert client.get(url).json() == book
    denied = client.post(retry + "/" + proposal["token"])
    assert denied.status_code == 409 and "confirm" in denied.json()["detail"]
    assert client.get(url).json() == book
    proposal = client.post(retry, json=opts).raise_for_status().json()
    updated = client.post(retry + "/" + proposal["token"] + "?confirm_boundaries=true").raise_for_status().json()
    assert updated["validation"]["status"] == "passed"
    assert updated["previous_edition"]["extraction_revision"] == "legacy"
    assert not updated.get("source_spans")
    assert [b for b in page_retry.blocks(updated) if b["source_page"] != 50] == [
        b for b in page_retry.blocks(book) if b["source_page"] != 50]
    assert updated["exports"] == book["exports"]
    for link in updated["exports"].values():
        with zipfile.ZipFile(io.BytesIO(client.get(link).content)) as archive:
            root = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            links = {a.get("href") for a in root.findall(".//{*}a")}
            assert {"#ref-note-49-1", "#note-49-1"} <= links
            assert any("Corrected harbour log." in "".join(e.itertext()) for e in root.findall(".//{*}em"))
            assert "EPUB/images/page-50.jpg" in archive.namelist()
            assert "Journal entry 50" not in "".join(root.itertext())

    # The first probe did not claim to map the rest of the book.
    second = client.post(retry, json=dict(opts, page=80, updated_at=updated["updated_at"])).raise_for_status().json()
    assert second["pages"] == [79, 80] and not second["uncertain_pages"]
    assert client.delete(retry + "/" + second["token"]).status_code == 204
    assert client.get(url).json() == updated
    restored = client.post(url + "/undo-rebuild").raise_for_status().json()
    assert restored["chapters"] == book["chapters"]
    assert {fmt: client.get(link).content for fmt, link in restored["exports"].items()} == original
    assert client.get(url + "/source").content == data


def test_changed_text_does_not_break_the_replayed_join_or_bypass_the_group_limit():
    saved = [dict(type="paragraph", id="b1", text="Edited.", source_page=6)]
    fresh = [dict(saved[0], text="In print.", source_end_page=14)]
    joins, mismatches = compare_boundaries(saved, fresh, 1, 17)
    assert joins == [(6, 14)] and mismatches == {6}
    book = dict(settings=dict(start_page=1, end_page=20), chapters=[dict(blocks=saved)])
    with pytest.raises(ValueError, match="Linked text spans pages"):
        page_retry.affected(book, 12, joins)
