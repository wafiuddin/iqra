"""Use the actual app and generated PDFs. Never touch a reader's chosen folder."""
import io
import threading
from uuid import uuid4
from zipfile import ZipFile

import pytest

from backend import delivery, ebook_folder, main, storage
from test_api import client, pdf_bytes, wait_book


FOLDER = "/api/library/folder"


def configure(client, folder, **fields):
    return client.put(FOLDER, json={"path": str(folder), **fields}).raise_for_status().json()


def upload(client, batch=False):
    result = client.post("/api/books", params={"batch_id": str(uuid4())} if batch else {},
                         files={"file": ("Harbour.pdf", pdf_bytes(), "application/pdf")})
    return wait_book(client, result.raise_for_status().json()["id"])


def test_settings_are_local_versioned_and_picker_needs_explicit_commit(client, tmp_path, monkeypatch):
    original = client.get(FOLDER).raise_for_status().json()
    assert not original["path"] and not original["available"]
    folder = tmp_path / "Ebooks"
    folder.mkdir()
    assert client.put(FOLDER, json={"path": str(folder)}, headers={"Origin": "https://example.net"}).status_code == 403
    monkeypatch.setattr(ebook_folder, "choose", lambda: {"path": str(folder)})
    assert client.post(FOLDER + "/choose").json() == {"path": str(folder)}
    assert client.get(FOLDER).json() == original
    target = configure(client, folder, auto=False, format="epub", revision=original["revision"])
    assert target["available"] and client.get(FOLDER).json() == target
    assert client.put(FOLDER, json={"path": "", "revision": original["revision"]}).status_code == 409
    assert client.put(FOLDER, json={"path": str(storage.BOOKS)}).status_code == 409
    assert client.get(FOLDER).json() == target
    assert client.put(FOLDER, json={"path": "", "revision": target["revision"]}).json()["path"] == ""


@pytest.mark.parametrize("batch", [False, True])
def test_approved_automatic_copies_are_the_actual_downloads_and_survive_deletion(client, tmp_path, batch):
    folder = tmp_path / "My ebooks"
    folder.mkdir()
    prefs = configure(client, folder)
    book = upload(client, batch)
    report = book["folder_copy"]
    assert report["revision"] == prefs["revision"]
    assert report["files"].keys() == book["exports"].keys()
    url = "/api/books/" + book["id"]
    saved = {name: client.get(book["exports"][fmt]).content for fmt, name in report["files"].items()}
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == saved
    assert client.get("/api/books").json()[0]["folder_copy"] == report
    assert "folder_copy" not in storage.read_book(book["id"])
    assert client.delete(url).status_code == 204
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == saved


def test_manual_save_stale_requests_collection_privacy_and_reexport(client, tmp_path):
    folder = tmp_path / "Only finished books"
    folder.mkdir()
    prefs = configure(client, folder, auto=False, format="epub")
    book = upload(client)
    assert not list(folder.iterdir())
    url = "/api/books/" + book["id"]
    previous = storage.read_book(book["id"])
    shelf = {"status": "want", "collections": ["  Night   shelf ", "NIGHT SHELF", "قصص"]}
    result = client.put(url + "/shelf", json=shelf).raise_for_status().json()
    assert result["collections"] == ["Night shelf", "قصص"]
    assert client.put(url + "/shelf", json=shelf).status_code == 409
    assert client.put(url + "/shelf", json=dict(result, collections=["  "])).status_code == 422
    assert client.put(url + "/shelf", json=dict(result, status="hidden")).status_code == 422
    assert client.get("/api/books").json()[0]["shelf"] == result
    assert client.get(url).json() == previous
    body = dict(updated_at=book["updated_at"], revision=prefs["revision"])
    for key in body:
        assert client.post(url + "/save-copy", json={**body, key: "stale"}).status_code == 409
    assert not list(folder.iterdir())
    for _ in range(2):
        response = client.post(url + "/save-copy", json=body).raise_for_status().json()
        assert list(response["files"]) == ["epub"]
    file, = folder.iterdir()
    assert file.read_bytes() == client.get(book["exports"]["epub"]).content
    assert storage.read_book(book["id"]) == previous
    with ZipFile(io.BytesIO(client.get(url + "/backup").raise_for_status().content)) as archive:
        assert not any("shelf" in p or "folder" in p for p in archive.namelist())
        for name in archive.namelist():
            if name.endswith(".json"):
                assert b"Night shelf" not in archive.read(name)
                assert str(folder).encode() not in archive.read(name)
    changed = client.put(url, json={"metadata": dict(book["metadata"], title="Second edition")}).json()
    assert client.post(url + "/save-copy", json=dict(body, updated_at=changed["updated_at"])).status_code == 409
    assert not client.get(url).json().get("folder_copy")
    configure(client, folder, auto=True, format="epub")
    client.post(url + "/export", json={"format": "epub"}).raise_for_status()
    second = wait_book(client, book["id"])
    assert second["folder_copy"]["files"] == {"epub": "Second edition.epub"}
    assert client.get("/api/books").json()[0]["shelf"] == result
    assert len(list(folder.iterdir())) == 2


def test_disconnected_drive_and_changed_preference_do_not_lose_an_edition(client, tmp_path):
    folder = tmp_path / "Drive"
    folder.mkdir()
    original = configure(client, folder)
    folder.rename(tmp_path / "unmounted")
    assert not client.get(FOLDER).json()["available"]
    book = upload(client)
    assert book["status"] == "ready" and book["folder_copy"]["error"]
    assert client.get(book["exports"]["epub"]).status_code == 200
    assert not folder.exists()
    folder.mkdir()
    configure(client, folder)
    delivery.after_export(book, original["revision"])
    assert not list(folder.iterdir())
    assert not delivery.pending


def test_automatic_save_skips_samples(client, tmp_path):
    folder = tmp_path / "Ebooks"
    folder.mkdir()
    configure(client, folder, format="epub")
    book = wait_book(client, client.post("/api/demo?sample=moon").json()["id"])
    assert "folder_copy" not in book and not list(folder.iterdir())
    assert main.delivery.automatic_revision(book) is None


def test_changing_destination_while_copying_never_redirects_this_job(client, tmp_path, monkeypatch):
    first = tmp_path / "first"
    other = tmp_path / "other"
    first.mkdir()
    other.mkdir()
    configure(client, first)
    entered, resume = threading.Event(), threading.Event()
    original = ebook_folder.copy_book

    def pause(book, **kwargs):
        entered.set()
        assert resume.wait(8)
        return original(book, **kwargs)

    monkeypatch.setattr(ebook_folder, "copy_book", pause)
    response = client.post("/api/books", files={"file": ("Rain.pdf", pdf_bytes(), "application/pdf")})
    key = response.raise_for_status().json()["id"]
    url = "/api/books/" + key
    try:
        assert entered.wait(90)
        assert client.get(url).json()["status"] == "exporting"
        assert client.get("/api/books").json()[0]["exports"] == {}
        assert client.delete(url).status_code == 409
        configure(client, other)
    finally:
        resume.set()
    book = wait_book(client, key)
    assert not list(first.iterdir()) and not list(other.iterdir())
    assert client.get(book["exports"]["epub"]).status_code == 200
    assert key not in delivery.pending
