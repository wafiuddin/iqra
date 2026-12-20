"""Original fixtures only. No imports touch the running user's library."""
import io
import json
import stat
import uuid
import zipfile
from types import SimpleNamespace

import pymupdf
import pytest
from PIL import Image

from backend import portable, storage
from backend.models import Settings
from test_api import client, wait_book


def _poster():
    stream = io.BytesIO()
    Image.new("RGB", (400, 600), "navy").save(stream, "JPEG")
    return stream.getvalue()


def test_restore_as_new_edition_with_edits_cover_and_undo(client):
    book_id = client.post("/api/demo?sample=jawi").raise_for_status().json()["id"]
    original = wait_book(client, book_id)
    url = "/api/books/" + book_id
    source = client.get(url + "/source").content
    tagged = "ڤڠݢيلن دري بولن"
    first = next(b for ch in original["chapters"] for b in ch["blocks"] if b["type"] == "paragraph")
    first.update(text=tagged, runs=[dict(text=tagged, italic=True)])
    saved = client.put(url, json={"chapters": original["chapters"],
                                  "metadata": dict(original["metadata"], title="Moon journal")}).raise_for_status().json()
    assert not saved["exports"]
    custom = client.post(url + "/cover/upload", files={"file": ("blue.jpg", _poster(), "image/jpeg")})
    custom.raise_for_status()
    cover = client.get(url + "/assets/cover.jpg").content
    client.post(url + "/reprocess", json={"settings": original["settings"]}).raise_for_status()
    current = wait_book(client, book_id)
    before = {fmt: client.get(link).content for fmt, link in current["exports"].items()}
    backup = client.get(url + "/backup").raise_for_status()
    assert backup.headers["content-type"] == "application/zip"
    assert not list(storage.DATA.glob(".portable-*"))
    with zipfile.ZipFile(io.BytesIO(backup.content)) as archive:
        assert archive.read("source.pdf") == source
        assert "previous/edition.json" in archive.namelist()
        assert archive.read("current/assets/cover.jpg") == cover
        assert not any("exports" in name or "log" in name for name in archive.namelist())
        assert book_id.encode() not in archive.read("current/edition.json")
    restored = client.post("/api/restore", files={"file": ("journal.iqra.zip", backup.content)}).raise_for_status()
    assert restored.status_code == 201
    copy = restored.json()
    assert copy["id"] != book_id and copy["extraction_revision"] != current["extraction_revision"]
    assert "sample" not in copy and "batch_id" not in copy
    assert copy["chapters"] == current["chapters"]
    assert copy["settings"] == current["settings"] and copy["metadata"] == current["metadata"]
    assert copy["validation"]["status"] == "passed"
    assert set(copy["exports"]) == set(current["exports"])
    new_url = "/api/books/" + copy["id"]
    assert client.get(new_url + "/source").content == source
    assert client.get(new_url + "/assets/cover.jpg").content == cover
    assert storage.book_dir(copy["id"]).joinpath("custom-cover.jpg").read_bytes() == cover
    for link in copy["exports"].values():
        assert link.startswith(new_url + "/download/")
        with zipfile.ZipFile(io.BytesIO(client.get(link).content)) as archive:
            assert str(uuid.UUID(copy["id"])).encode() in archive.read("EPUB/package.opf")
            assert archive.read("EPUB/images/cover.jpg") == cover

    # The older edition had saved edits and no current exports. Restore
    # reconstructs both downloads instead of copying potentially stale files.
    undo = client.post(new_url + "/undo-rebuild").raise_for_status().json()
    assert undo["chapters"] == saved["chapters"] and "previous_edition" not in undo
    assert client.get(new_url + "/assets/cover.jpg").content == cover
    assert undo["validation"]["status"] == "passed"
    for link in undo["exports"].values():
        with zipfile.ZipFile(io.BytesIO(client.get(link).content)) as archive:
            assert any(tagged.encode() in archive.read(n) for n in archive.namelist() if n.endswith(".xhtml"))
    client.post(new_url + "/cover/reset").raise_for_status()
    assert client.get(new_url + "/assets/cover.jpg").content != cover
    assert client.get(url).json() == current
    assert {fmt: client.get(link).content for fmt, link in current["exports"].items()} == before
    assert not list(storage.DATA.glob(".portable-*"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    library = tmp_path / "old" / "books"
    monkeypatch.setattr(storage, "BOOKS", library)
    book = dict(id=uuid.uuid4().hex, filename="Market.pdf", status="ready", settings=Settings(cover_page=None).model_dump(),
                metadata={"title": "Market notes", "author": "R. Lee"}, stats={"total_pages": 1},
                chapters=[dict(id="c", title="Opening", source_page=1, blocks=[
                    dict(id="b", source_page=1, type="paragraph", text="Fruit at dawn.")])])
    directory = storage.book_dir(book["id"])
    (directory / "assets").mkdir(parents=True)
    (directory / "assets" / "source-1.jpg").write_bytes(_poster())
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 160), "Fruit at dawn.")
        pdf.save(directory / "source.pdf")
    storage.save_book(book)
    return book


def _archive(book):
    path = portable.backup(book)
    try:
        with zipfile.ZipFile(path) as archive:
            return {name: archive.read(name) for name in archive.namelist()}
    finally:
        path.unlink()


def _upload(entries, compression=zipfile.ZIP_STORED):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compression) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return stream


@pytest.mark.parametrize("bad", [
    "traversal", "symlink", "collision", "compress", "job", "injected", "unsafe", "missing",
    "not-image", "not-pdf", "unexpected-page", "wrong-version",
])
def test_bad_archives_never_publish(project, bad):
    entries = _archive(project)
    edition = json.loads(entries["current/edition.json"])
    if bad == "traversal":
        entries["../../escape"] = b"bad"
    if bad == "symlink":
        symlink = zipfile.ZipInfo("current/assets/source-1.jpg")
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        entries[symlink] = entries.pop(symlink.filename)
    if bad == "collision":
        entries["Current/Assets/source-1.jpg"] = _poster()
    if bad == "job":
        edition["exports"] = {"epub": "untrusted"}
    if bad == "injected":
        entries["current/exports/book.epub"] = b"untrusted ebook"
    if bad == "unsafe":
        edition["contents"]["chapters"][0]["blocks"][0].update(type="image", src="../../../source-1.jpg")
    if bad == "missing":
        del entries["current/assets/source-1.jpg"]
    if bad == "not-image":
        entries["current/assets/source-1.jpg"] = b"<html>untrusted</html>"
    if bad == "not-pdf":
        entries["source.pdf"] = b"%PDF-broken"
    if bad == "unexpected-page":
        edition["contents"]["chapters"][0]["blocks"][0]["source_page"] = 4
    if bad == "wrong-version":
        entries["manifest.json"] = json.dumps(dict(json.loads(entries["manifest.json"]), version=20))
    entries["current/edition.json"] = json.dumps(edition)
    with pytest.raises(ValueError):
        portable.restore(_upload(entries, zipfile.ZIP_DEFLATED if bad == "compress" else zipfile.ZIP_STORED))
    assert [f.name for f in storage.BOOKS.iterdir()] == [project["id"]]
    assert not list(storage.BOOKS.parent.glob(".portable-*"))
    assert not list(storage.BOOKS.parent.rglob("escape"))


def test_new_library_and_interrupted_restore(project, monkeypatch, tmp_path):
    archive = _archive(project)
    new = tmp_path / "new" / "books"
    new.mkdir(parents=True)
    monkeypatch.setattr(storage, "BOOKS", new)

    with monkeypatch.context() as scoped:
        def interrupted(*args):
            raise OSError("out of space")
        scoped.setattr(portable.worker, "prepare_exports", interrupted)
        with pytest.raises(ValueError):
            portable.restore(_upload(archive))
    assert not list(new.iterdir()) and not list(new.parent.glob(".portable-*"))
    restored = portable.restore(_upload(archive))
    assert storage.read_book(restored["id"]) == restored
    assert restored["id"] != project["id"] and restored["validation"]["status"] == "passed"
    assert restored["metadata"]["author"] == "R. Lee"
    with monkeypatch.context() as scoped:
        scoped.setattr(portable, "uuid", SimpleNamespace(uuid4=lambda: uuid.UUID(restored["id"])))
        scoped.setattr(portable.worker, "prepare_exports", lambda *args: None)
        with pytest.raises(ValueError):
            portable.restore(_upload(archive))
    assert storage.read_book(restored["id"]) == restored
    assert not list(new.parent.glob(".portable-*"))


def test_limits_and_orphans(project, monkeypatch):
    archive = _archive(project)
    with pytest.raises(ValueError):
        portable.backup(dict(project, status="processing"))
    monkeypatch.setattr(portable, "MAX_ARCHIVE", 128)
    with pytest.raises(ValueError):
        portable.backup(project)
    with pytest.raises(ValueError):
        portable.restore(_upload(archive))
    parent = storage.BOOKS.parent
    assert not list(parent.glob(".portable-*"))
    (parent / ".portable-abcd1234").mkdir()
    (parent / ".portable-abcd5678.zip").touch()
    (parent / ".portable-private").mkdir()
    portable.cleanup()
    assert sorted(p.name for p in parent.glob(".portable-*")) == [".portable-private"]


def test_corrupt_upload_returns_safe_client_error(client):
    rejected = client.post("/api/restore", files={"file": ("bad.zip", b"bad file")})
    assert rejected.status_code == 400
    assert client.get("/api/books").json() == []
