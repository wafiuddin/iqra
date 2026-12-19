import io
import json
import zipfile

import pymupdf
import pytest

from backend import page_retry, storage
from backend.extract import extract_document
from test_api import client, wait_book


def test_page_twelve_replacement_is_local_and_reversible(client):
    with pymupdf.open() as doc:
        for n in range(1, 14):
            page = doc.new_page()
            page.insert_text((50, 150), f"Page {n} contains the original printed sentence about the orchard.")
        data = doc.tobytes()
    response = client.post("/api/books", files={"file": ("orchard.pdf", data)},
                           data={"settings": json.dumps({"start_page": 11, "cover_page": None})})
    book = wait_book(client, response.json()["id"])
    url = "/api/books/" + book["id"]
    for b in page_retry.blocks(book):
        if b["source_page"] in (11, 13):
            b["text"] = f'Keep correction {b["source_page"]}.'
    book = client.put(url, json={"chapters": book["chapters"]}).raise_for_status().json()
    opts = dict(page=12, mode="facsimile", updated_at=book["updated_at"])
    retry = url + "/page-retry"
    assert client.post(retry, json=dict(opts, page=1)).status_code == 409
    assert client.post(retry, json=dict(opts, mode="ocr", ocr_language="../eng")).status_code == 422
    proposal = client.post(retry, json=opts).raise_for_status().json()
    assert proposal["pages"] == [12]
    assert "page-12.jpg" in proposal["images"]
    assert client.delete(retry + "/" + proposal["token"]).status_code == 204
    assert client.get(url).json() == book
    assert not list(storage.book_dir(book["id"]).glob(".edition-next-*"))
    stale = client.post(retry, json=opts).json()
    book = client.put(url, json={"metadata": dict(book["metadata"], title="New title")}).json()
    assert client.post(retry + "/" + stale["token"]).status_code == 409
    assert client.get(url).json() == book
    proposal = client.post(retry, json=dict(opts, updated_at=book["updated_at"])).json()
    updated = client.post(retry + "/" + proposal["token"]).raise_for_status().json()
    assert updated["settings"] == book["settings"]
    assert updated["metadata"] == book["metadata"]
    assert updated["stats"]["preserved_pages"] == 1
    assert [b for b in page_retry.blocks(updated) if b["source_page"] != 12] == [
        b for b in page_retry.blocks(book) if b["source_page"] != 12]
    for link in updated["exports"].values():
        with zipfile.ZipFile(io.BytesIO(client.get(link).content)) as archive:
            text = b"".join(archive.read(p) for p in archive.namelist() if p.endswith(".xhtml"))
            assert b"Keep correction 11" in text and b"Keep correction 13" in text
            assert b"original printed sentence" not in text
    text = client.post(retry, json=dict(opts, mode="reflow", updated_at=updated["updated_at"])).json()
    assert "original printed sentence" in text["replacement"][0]["text"]
    assert client.delete(retry + "/" + text["token"]).status_code == 204
    restored = client.post(url + "/undo-rebuild").json()
    assert restored["chapters"] == book["chapters"]
    assert restored["exports"] == {}
    assert client.get(url + "/source").content == data


def test_joined_pages_travel_together(tmp_path):
    source = tmp_path / "join.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((48, 750), "We looked towards the west and caught sight of the")
        doc.new_page().insert_text((48, 120), "tiny blue boat sailing on the sea.")
        doc.save(source)
    book = extract_document(str(source), str(tmp_path / "assets"), {"cover_page": None})
    book["settings"] = dict(start_page=1, end_page=None)
    assert page_retry.blocks(book)[0]["source_end_page"] == 2
    assert page_retry.affected(book, 2) == ([1, 2], 0)
    assert page_retry.affected(book, 1) == ([1, 2], 0)


def test_cross_page_notes_and_manual_splits():
    body = {"type": "paragraph", "source_page": 11, "id": "b", "runs": [{"note_id": "note-12-1"}]}
    note = {"type": "footnote", "source_page": 12, "id": "note-12-1"}
    book = dict(source_spans=True, settings=dict(start_page=11, end_page=13),
                chapters=[dict(blocks=[body, note])])
    assert page_retry.affected(book, 12) == ([11, 12], 0)
    book["chapters"] = [dict(blocks=[body]), dict(blocks=[note])]
    with pytest.raises(ValueError, match="chapter split"):
        page_retry.affected(book, 11)
    del book["source_spans"]
    with pytest.raises(ValueError, match="older edition"):
        page_retry.affected(book, 11)


def test_retry_preserves_a_verified_destination_for_an_unchanged_row():
    row = dict(type="toc-entry", source_page=2, text="The orchard", page_label="iii")
    book = dict(chapters=[dict(blocks=[dict(row, target_page=4), dict(type="heading", source_page=4)])])
    notes = [dict(code="contents_unlinked", pages=[2])]
    replacement = [row.copy()]
    page_retry._preserve_links(book, [2], replacement, notes)
    assert not notes and replacement[0]["target_page"] == 4
    replacement = [row.copy(), row.copy()]
    page_retry._preserve_links(book, [2], replacement, notes)
    assert notes and all("target_page" not in b for b in replacement)
