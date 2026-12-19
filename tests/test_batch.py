import io
import json
import subprocess
import sys
import threading
import time
import uuid
import zipfile

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend import batch, editions, epub, main, storage


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    data = tmp_path / "data"
    for key in ("IQRA_DATA_DIR", "FOLIO_DATA_DIR"):
        monkeypatch.setenv(key, str(data))
    monkeypatch.setattr(storage, "DATA", data)
    monkeypatch.setattr(storage, "BOOKS", data / "books")
    monkeypatch.setattr(main, "BOOKS", storage.BOOKS)
    yield
    for future in list(main.jobs.values()):
        future.result(timeout=120)


def document(kind="novel"):
    with pymupdf.open() as doc:
        page = doc.new_page()
        if kind != "scan":
            page.insert_text((40, 70), "A new chapter begins in the garden. Three birds fly over the gate.")
        if kind != "novel":
            image = Image.new("RGB", (600, 600), "white")
            draw = ImageDraw.Draw(image)
            if kind == "scan":
                for y in range(60, 530, 24):
                    draw.text((60, y), "A letter arrived in the morning.", fill="black")
            else:
                draw.ellipse((5, 5, 590, 590), fill="navy")
            stream = io.BytesIO()
            image.save(stream, "PNG")
            page.insert_image((0, 0, 595, 842) if kind == "scan" else (50, 130, 300, 380), stream=stream.getvalue())
        return doc.tobytes()


def upload(client, group, filename, contents):
    return client.post("/api/books", params={"batch_id": group},
                       files={"file": (filename, contents, "application/pdf")},
                       data={"settings": json.dumps({"ocr": "off", "cover_page": None})})


def wait(client, book):
    future = main.jobs.get(book["id"])
    if future:
        future.result(timeout=120)
    return client.get("/api/books/" + book["id"]).json()


def test_novel_invalid_file_scan_and_illustrated_book_share_one_queue():
    with TestClient(main.app) as client:
        group = str(uuid.uuid4())
        first = upload(client, group, "novel.pdf", document()).json()
        assert first["batch_id"] == group
        assert first["batch_status"] == "pending"
        assert upload(client, group, "bad.pdf", b"rejected").status_code == 400
        assert upload(client, "wrong", "bad.pdf", b"rejected").status_code == 422
        damaged = upload(client, group, "damaged.pdf", b"%PDF-1.5\nCorrupt").json()
        scan = upload(client, group, "scan.pdf", document("scan")).json()
        illustrated = upload(client, group, "art.pdf", document("art")).json()
        assert scan["status"] == illustrated["status"] == "queued"
        novel = wait(client, first)
        assert novel["batch_status"] == "complete"
        original = client.get(novel["exports"]["epub"]).content
        assert wait(client, damaged)["batch_status"] == "failed"
        scanned, art = wait(client, scan), wait(client, illustrated)
        assert scanned["stats"]["preserved_pages"] == 1
        assert art["stats"]["images"] == 1
        for book in (novel, scanned, art):
            assert book["batch_id"] == group
            assert book["batch_status"] == "complete"
            assert book["status"] == "ready" and not book.get("error")
            assert book["validation"]["status"] == "passed"
            assert set(book["exports"]) == ({"epub", "kepub"} if storage.tool_path("kepubify") else {"epub"})
            directory = storage.book_dir(book["id"])
            assert not list(directory.glob(".edition-*"))
            blocks = [block for chapter in book["chapters"] for block in chapter["blocks"]]
            if book is not scanned:
                assert any("Three birds fly over the gate." in block.get("text", "") for block in blocks)
            images = [(directory / "assets" / block["src"]).read_bytes() for block in blocks if block["type"] == "image"]
            for path in (directory / "exports").iterdir():
                assert not epub.validate_structure(path)
                with zipfile.ZipFile(path) as archive:
                    if book is not scanned:
                        assert any(b"Three birds fly over the gate." in archive.read(name)
                                   for name in archive.namelist() if name.endswith(".xhtml"))
                    artwork = [archive.read(name) for name in archive.namelist() if name.endswith((".jpg", ".png"))]
                    assert all(image in artwork for image in images)
        shelf = client.get("/api/books").json()
        assert len(shelf) == 4
        assert all("chapters" not in item for item in shelf)
        assert client.get(novel["exports"]["epub"]).content == original
        url = "/api/books/" + first["id"]
        assert client.post(url + "/cancel").status_code == 409
        assert client.post(url + "/retry").status_code == 409


def test_cancel_queued_and_running_import_then_retry(client_process):
    with TestClient(main.app) as client:
        group = str(uuid.uuid4())
        raw = document()
        current = upload(client, group, "first.pdf", raw).json()
        queued = upload(client, group, "next.pdf", raw).json()
        url = "/api/books/" + current["id"]
        next_url = "/api/books/" + queued["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and client.get(url).json()["progress"] != 52:
            time.sleep(0.03)
        assert client.get(url).json()["progress"] == 52
        shelf = {book["id"]: book for book in client.get("/api/books").json()}
        assert shelf[current["id"]]["stage"] == "Reading page 4"
        assert shelf[queued["id"]]["status"] == "queued"
        assert client.post(url + "/cancel", headers={"origin": "https://unrelated.example"}).status_code == 403
        assert client.post(url + "/retry").status_code == 409
        assert client.delete(next_url).status_code == 409
        for endpoint in (next_url, url):
            response = client.post(endpoint + "/cancel")
            assert response.status_code == 200, response.text
            cancelled = response.json()
            assert cancelled["status"] == "error" and cancelled["batch_status"] == "cancelled"
            assert not cancelled["exports"] and not cancelled["chapters"]
            assert client.get(endpoint + "/source").content == raw
            assert client.post(endpoint + "/cancel").status_code == 409
        assert len(client_process) == 1
        assert client_process[0].poll() is not None
        assert not main.batch_jobs and not main.jobs
        retried = client.post(url + "/retry")
        assert retried.status_code == 202
        assert client.post(url + "/retry").status_code == 409
        complete = wait(client, retried.json())
        assert complete["id"] == current["id"] and complete["batch_id"] == group
        assert complete["batch_status"] == "complete"
        assert complete["settings"] == current["settings"]
        assert complete["exports"] and not complete["error"]
        assert not list(storage.book_dir(current["id"]).glob(".edition-*"))
        assert client.get(next_url).json()["batch_status"] == "cancelled"


def test_cancel_after_export_but_before_publication_keeps_only_input(monkeypatch):
    prepared = threading.Event()

    def ready(task):
        task.staged = editions.stage(task.book)
        (task.staged / "assets").mkdir()
        (task.staged / "exports").mkdir()
        (task.staged / "exports/book.epub").write_bytes(b"unpublished")
        candidate = dict(task.book, batch_status="complete", status="ready", exports={"epub": "unpublished"})
        prepared.set()
        task.cancelled.wait(10)
        return candidate

    monkeypatch.setattr(batch.Import, "prepare", ready)
    with TestClient(main.app) as client:
        current = upload(client, str(uuid.uuid4()), "cancel.pdf", document()).json()
        assert prepared.wait(5)
        url = "/api/books/" + current["id"]
        assert client.post(url + "/cancel").json()["batch_status"] == "cancelled"
        assert client.get(url + "/download/epub").status_code == 404
        assert {p.name for p in storage.book_dir(current["id"]).iterdir()} == {"source.pdf", "book.json"}


@pytest.fixture
def client_process(monkeypatch):
    """Leave the first real child process waiting long enough to cancel."""
    processes = []
    popen = subprocess.Popen

    def start(command, *args, **kwargs):
        if not processes and command[2] == "backend.batch":
            script = ("import json,sys,time; from pathlib import Path; "
                      "(Path(sys.argv[1])/'progress.json').write_text(json.dumps(dict(stage='Reading page 4',progress=52))); "
                      "time.sleep(60)")
            process = popen([sys.executable, "-c", script, command[-1]], *args, **kwargs)
            processes.append(process)
            return process
        return popen(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", start)
    yield processes
    for process in processes:
        if process.poll() is None:
            process.terminate()


def test_restart_preserves_source_and_recovers_only_batch_imports():
    ordinary = main.new_book("ordinary.pdf", main.Settings().model_dump())
    storage.save_book(ordinary)
    interrupted = main.new_book("interrupted.pdf", main.Settings().model_dump())
    interrupted.update(status="processing", batch_id=str(uuid.uuid4()), batch_status="pending")
    directory = storage.book_dir(interrupted["id"])
    original = document()
    (directory / "source.pdf").write_bytes(original)
    storage.save_book(interrupted)
    staged = editions.stage(interrupted)
    with TestClient(main.app) as client:
        url = "/api/books/" + interrupted["id"]
        failed = client.get(url).json()
        assert failed["status"] == "error" and failed["batch_status"] == "failed"
        assert client.get(url + "/source").content == original
        assert not staged.exists()
        assert wait(client, client.post(url + "/retry").json())["batch_status"] == "complete"
        other = "/api/books/" + ordinary["id"]
        assert "batch_status" not in client.get(other).json()
        assert client.post(other + "/retry").status_code == 409
        assert client.post(other + "/cancel").status_code == 409


def test_failed_import_can_retry_with_different_settings():
    with TestClient(main.app) as client:
        response = client.post("/api/books", params={"batch_id": str(uuid.uuid4())},
                               files={"file": ("range.pdf", document(), "application/pdf")},
                               data={"settings": '{"start_page":100}'})
        failed = wait(client, response.json())
        assert failed["batch_status"] == "failed"
        url = "/api/books/" + failed["id"]
        recovered = wait(client, client.post(url + "/reprocess", json={"settings": {"cover_page": None}}).json())
        assert recovered["batch_status"] == "complete" and recovered["status"] == "ready"
        assert recovered["exports"]
        # A later rebuild must retain the existing edition and follow the
        # ordinary rollback path instead of treating this as a fresh import.
        response = client.post(url + "/reprocess", json={"settings": {"start_page": 100}})
        assert response.json()["batch_status"] == "complete"
        assert client.post(url + "/cancel").status_code == 409
        after = wait(client, response.json())
        assert after["error"] and after["status"] == "ready"
        assert after["exports"] == recovered["exports"]
        assert after["extraction_revision"] == recovered["extraction_revision"]
