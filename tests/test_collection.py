from io import BytesIO
import uuid
from zipfile import ZipFile

import pytest

from backend import storage
from test_api import client


def saved(title, status="ready", batch_status=None):
    key = uuid.uuid4().hex
    root = storage.book_dir(key)
    (root / "exports").mkdir(parents=True)
    (root / "source.pdf").write_bytes(b"original")
    for fmt in ("epub", "kepub.epub"):
        (root / "exports" / ("book." + fmt)).write_bytes((key + fmt).encode())
    storage.save_book(dict(id=key, metadata={"title": title}, status=status, batch_status=batch_status,
                           exports={"epub": "available", "kepub": "available"}, validation={"status":"passed"}))
    return key


@pytest.mark.parametrize("fmt,suffix", [("epub", ".epub"), ("kepub", ".kepub.epub")])
def test_only_checked_finished_books_enter_one_download(client, fmt, suffix):
    first, second = saved("../First"), saved("First")
    ignored = [saved("Awaiting", "queued"), saved("Still converting", batch_status="pending"),
               saved("Interrupted", batch_status="failed"), saved("Cancelled", batch_status="cancelled")]
    failed = storage.read_book(saved("Unchecked"))
    failed["validation"]["status"] = "failed"
    storage.save_book(failed)
    ignored.append(failed["id"])
    url = "/api/library/download"
    response = client.post(url, json=dict(format=fmt, ids=[first, second, first, *ignored]))
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as files:
        assert files.namelist() == ["First" + suffix, "First (2)" + suffix]
        for name, key in zip(files.namelist(), [first, second]):
            assert files.read(name) == (storage.book_dir(key)/"exports"/("book"+suffix)).read_bytes()
    assert client.post(url, json=dict(format=fmt, ids=ignored)).status_code == 409
    assert client.post(url, json=dict(format=fmt, ids=[first]*201)).status_code == 422


def test_source_and_undo_are_accounted_for_separately(client):
    key = saved("A first edition")
    root = storage.book_dir(key)
    older = root / ".edition-legacy"
    older.mkdir()
    (older / "book.json").write_bytes(b"prior")
    info = client.get("/api/library/usage").json()
    row, = info["books"]
    assert row["source"] == 8 and row["undo"] == 5
    assert info["total"] == row["total"] == sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
