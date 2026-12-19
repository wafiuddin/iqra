import io
import json
import sys
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import editions, epub, main, storage, worker


@pytest.fixture(autouse=True)
def temporary_library(tmp_path, monkeypatch):
    data = tmp_path / "data"
    for key in ("IQRA_DATA_DIR", "FOLIO_DATA_DIR"):
        monkeypatch.setenv(key, str(data))
    monkeypatch.setattr(storage, "DATA", data)
    monkeypatch.setattr(storage, "BOOKS", data / "books")
    monkeypatch.setattr(main, "BOOKS", storage.BOOKS)
    yield
    for future in list(main.jobs.values()):
        future.result(timeout=120)


def finish(client, response, *, failed=False):
    assert response.status_code == 202, response.text
    book_id = response.json()["id"]
    future = main.jobs.get(book_id)
    if future:
        future.result(timeout=120)
    book = client.get("/api/books/" + book_id).json()
    assert book["status"] == "ready", book.get("error")
    assert bool(book.get("error")) == failed, book.get("error")
    return book


def downloads(client, book):
    files = {}
    for fmt, url in book["exports"].items():
        response = client.get(url)
        assert response.status_code == 200
        files[fmt] = response.content
    return files


def test_rebuild_and_undo_recover_edited_jawi_cover_and_exact_downloads():
    with TestClient(main.app) as client:
        book = finish(client, client.post("/api/demo?sample=jawi"))
        assert "previous_edition" not in book
        url = "/api/books/" + book["id"]
        directory = storage.book_dir(book["id"])
        pdf = client.get(url + "/source").content
        index, first = next((i, c) for i, c in enumerate(book["chapters"])
                            if len(c["blocks"]) > 1 and any(b["type"] == "paragraph" for b in c["blocks"]))
        correction = "ڤڠݢيلن دري بولن"
        paragraph = next(b for b in first["blocks"] if b["type"] == "paragraph")
        paragraph.update(text=correction)
        paragraph.pop("runs", None)
        split = first["blocks"].pop()
        book["chapters"].insert(index + 1, {"id": "split", "title": "باب بهارو", "source_page": split["source_page"], "blocks": [split]})
        edit = client.put(url, json={"chapters": book["chapters"], "metadata": dict(book["metadata"], title="Jawi edition"),
                                     "settings": dict(book["settings"], line_height=1.8)})
        assert edit.status_code == 200, edit.text
        pixels = io.BytesIO()
        Image.new("RGB", (400, 600), "navy").save(pixels, "PNG")
        upload = client.post(url + "/cover/upload", files={"file": ("navy.png", pixels.getvalue(), "image/png")})
        assert upload.status_code == 200, upload.text
        cover = client.get(url + "/assets/cover.jpg").content
        formats = "both" if storage.tool_path("kepubify") else "epub"
        saved = finish(client, client.post(url + "/export", json={"format": formats}))
        assert saved["extraction_revision"] == book["extraction_revision"]
        original = downloads(client, saved)
        assert set(original) == ({"epub", "kepub"} if formats == "both" else {"epub"})
        for data in original.values():
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                assert any(correction.encode() in archive.read(name) for name in archive.namelist() if name.endswith(".xhtml"))

        def fail_rebuild(current, expected):
            invalid = dict(current["settings"], start_page=100, end_page=101)
            failed = finish(client, client.post(url + "/reprocess", json={"settings": invalid}), failed=True)
            for key in ("chapters", "settings", "metadata", "stats", "validation", "cover", "extraction_revision", "previous_edition"):
                assert failed.get(key) == current.get(key)
            assert client.get(url + "/assets/cover.jpg").content == cover
            assert downloads(client, failed) == expected
            assert "rebuild_from" not in failed
            return failed

        before = fail_rebuild(saved, original)
        options = dict(saved["settings"], mode="facsimile", start_page=2)
        rebuilt = finish(client, client.post(url + "/reprocess", json={"settings": options}))
        assert rebuilt["extraction_revision"] != saved["extraction_revision"]
        assert rebuilt["chapters"] != saved["chapters"]
        assert rebuilt["metadata"] == saved["metadata"]
        assert rebuilt["previous_edition"] == {
            "extraction_revision": saved["extraction_revision"], "saved_at": before["updated_at"],
            "title": "Jawi edition", "pages": saved["stats"]["pages"], "chapters": len(saved["chapters"]),
        }
        assert "chapters" not in client.get("/api/books").json()[0]
        assert list(directory.rglob("source.pdf")) == [directory / "source.pdf"]
        downloads_before = downloads(client, rebuilt)
        assert downloads_before.keys() == original.keys()
        for fmt, data in downloads_before.items():
            assert data != original[fmt]
        fail_rebuild(rebuilt, downloads_before)
        assert client.post(url + "/cover/reset").status_code == 200
        assert client.get(url + "/assets/cover.jpg").content != cover
        response = client.post(url + "/undo-rebuild")
        assert response.status_code == 200, response.text
        restored = response.json()
        for key in ("chapters", "settings", "metadata", "stats", "warnings", "cover", "validation", "extraction_revision"):
            assert restored[key] == saved[key]
        assert "previous_edition" not in restored
        assert (directory / "custom-cover.jpg").read_bytes() == client.get(url + "/assets/cover.jpg").content == cover
        assert downloads(client, restored) == original
        assert client.get(url + "/source").content == pdf
        assert not list(directory.glob(".edition-*"))
        assert client.post(url + "/undo-rebuild").status_code == 409


def legacy():
    book = main.new_book("fixture.pdf", main.Settings(cover_page=None).model_dump())
    page = {"id": "image", "type": "image", "source_page": 1, "src": "page.jpg"}
    book.update(status="ready", chapters=[{"id": "c1", "title": "Original", "source_page": 1, "blocks": [page]}])
    directory = storage.book_dir(book["id"])
    (directory / "assets").mkdir()
    (directory / "assets/page.jpg").write_bytes(b"Original")
    (directory / "exports").mkdir()
    (directory / "exports/book.epub").write_bytes(b"stale")
    storage.atomic_json(directory / "metadata-scan.json", {"status": "ready"})
    storage.save_book(book)
    return book, directory


def replace(current, title="Replacement"):
    staged = editions.stage(current)
    (staged / "assets").mkdir()
    (staged / "assets/page.jpg").write_bytes(title.encode())
    candidate = deepcopy(current)
    candidate["chapters"][0]["title"] = title
    candidate["exports"] = {}
    return editions.publish(current, candidate, staged)


def test_legacy_undo_rejects_busy_and_damaged_projects_and_drops_dead_links():
    book, directory = legacy()
    book.update(exports={"epub": "old", "kepub": "missing"},
                validation={"status": "passed", "engine": "Prior check", "messages": []})
    storage.save_book(book)
    new = replace(book)
    assert new["previous_edition"]["extraction_revision"] == "legacy"
    assert not (directory / "metadata-scan.json").exists()
    url = "/api/books/" + book["id"]
    with TestClient(main.app) as client:
        undo = url + "/undo-rebuild"
        assert client.post(undo, headers={"origin": "https://unrelated.example"}).status_code == 403
        storage.save_book(dict(new, status="exporting"))
        assert client.post(undo).status_code == 409
        storage.save_book(new)
        main.reserve_metadata_scan(new)
        assert client.post(undo).status_code == 409
        (directory / "metadata-scan.json").unlink()
        previous = directory / ".edition-legacy/assets/page.jpg"
        previous.unlink()
        assert client.post(undo).status_code == 409
        assert storage.read_book(book["id"]) == new
        assert (directory / "assets/page.jpg").read_bytes() == b"Replacement"
        previous.write_bytes(b"Original")
        restored = client.post(undo).json()
        assert restored["chapters"] == book["chapters"]
        assert restored["exports"] == {}
        assert restored["validation"]["status"] == "not_run"
        assert client.get(url + "/download/epub").status_code == 404
        assert client.get(url + "/metadata-scan").json()["status"] == "ready"
        assert (directory / "assets/page.jpg").read_bytes() == b"Original"


def test_checkpoint_keeps_only_one_version_and_never_revives_invalidated_exports(monkeypatch):
    book, directory = legacy()
    current = replace(replace(book, "Second"), "Third")
    checkpoints = list(directory.glob(".edition-*"))
    assert len(checkpoints) == 1
    saved = json.loads((checkpoints[0] / "book.json").read_text())
    assert "previous_edition" not in saved
    assert saved["chapters"][0]["title"] == "Second"
    (checkpoints[0] / "exports").mkdir()
    (checkpoints[0] / "exports/book.epub").write_bytes(b"invalidated after an edit")
    monkeypatch.setattr(epub, "validate_structure", lambda _: [])
    restored = editions.restore(current)
    assert restored["exports"] == {}
    assert restored["chapters"] == saved["chapters"]
    assert (directory / "assets/page.jpg").read_bytes() == b"Second"
    assert not list(directory.glob(".edition-*"))


@pytest.mark.parametrize("undo", [False, True])
@pytest.mark.parametrize("committed", [False, True])
def test_recover_on_restart_before_or_after_atomic_commit(monkeypatch, undo, committed):
    book, directory = legacy()
    current = replace(book, "Second")

    def stop_worker(candidate):
        if committed:
            storage.save_book(candidate)
        raise KeyboardInterrupt()

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(editions, "save_book", stop_worker)
        if undo:
            editions.restore(current)
        else:
            replace(current, "Third")
    assert editions.exchanging(current)
    editions.stage(current)  # A crash before extraction finishes leaves a workspace too.
    with TestClient(main.app) as client:
        active = client.get("/api/books/" + book["id"]).json()
        expected = ("Original" if undo else "Third") if committed else "Second"
        assert active["chapters"][0]["title"] == expected
        assert (directory / "assets/page.jpg").read_bytes() == expected.encode()
        if not committed or not undo:
            restored = editions.restore(active)
            expected_prior = "Second" if committed else "Original"
            assert restored["chapters"][0]["title"] == expected_prior
            assert (directory / "assets/page.jpg").read_bytes() == expected_prior.encode()
        assert not list(directory.glob(".edition-*"))


def test_partial_rename_failure_rolls_back_in_place(monkeypatch):
    book, directory = legacy()
    rename = Path.rename

    def fail_once(path, target):
        if path == directory / "exports":
            raise OSError("simulated disk failure")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_once)
    with pytest.raises(OSError, match="simulated disk failure"):
        replace(book)
    assert storage.read_book(book["id"]) == book
    assert (directory / "assets/page.jpg").read_bytes() == b"Original"
    assert not list(directory.glob(".edition-*"))


@pytest.mark.parametrize("failed_format", ["epub", "kepub"])
def test_rebuild_export_failure_preserves_existing_files_and_settings(monkeypatch, failed_format):
    book, directory = legacy()
    page = directory / "assets/page.jpg"
    Image.new("RGB", (64, 64), "yellow").save(page)
    original = page.read_bytes()
    archive = directory / "exports/book.epub"
    epub.build_epub(book, directory, archive)
    published = archive.read_bytes()
    book.update(exports={"epub": f'/api/books/{book["id"]}/download/epub'},
                validation={"status": "passed", "engine": "Test", "messages": []})
    storage.save_book(book)
    monkeypatch.setattr(main.pool, "submit", lambda *_: None)
    main.reprocess(book["id"], main.Reprocess(settings=main.Settings(mode="facsimile")))
    main.jobs.pop(book["id"])
    assert "rebuild_from" not in main.library()[0]

    def extract(candidate, assets):
        assets.mkdir()
        (assets / "page.jpg").write_bytes(b"Replacement")
        return candidate

    def reject_kepub(epub, output, report):
        output.write_bytes(b"partial")
        raise ValueError("KEPUB failed")

    monkeypatch.setattr(worker, "_extract_candidate", extract)
    monkeypatch.setattr(worker, "tool_path", lambda _: "kepubify")
    if failed_format == "kepub":
        monkeypatch.setattr(epub, "build_epub", lambda book, path, dest: dest.write_bytes(published))
        monkeypatch.setattr(epub, "epubcheck_paths", lambda: None)
        monkeypatch.setattr(epub, "build_kepub", reject_kepub)
    else:
        monkeypatch.setattr(epub, "build_epub", lambda book, path, dest: dest.write_bytes(b"broken"))
    monkeypatch.setattr(sys, "argv", ["worker", book["id"], "extract", "auto-export"])
    with pytest.raises(SystemExit):
        worker.main()
    failed = storage.read_book(book["id"])
    assert ("KEPUB failed" if failed_format == "kepub" else "did not pass validation") in failed["error"]
    for key in ("settings", "exports", "validation", "chapters"):
        assert failed[key] == book[key]
    assert "rebuild_from" not in failed
    assert page.read_bytes() == original
    assert archive.read_bytes() == published
    assert not list(directory.glob(".edition-*"))


@pytest.mark.parametrize("old_format", [False, True])
def test_interrupted_rebuild_recovers_settings_on_startup(old_format):
    book, directory = legacy()
    saved = book["settings"]
    book.update(status="processing", settings=main.Settings(mode="facsimile").model_dump())
    if old_format:
        book["previous_settings"] = saved
    else:
        book["rebuild_from"] = {"settings": saved, "exports": {"epub": "corrupt"}}
    storage.save_book(book)
    editions.stage(book)
    with TestClient(main.app):
        recovered = storage.read_book(book["id"])
        assert recovered["status"] == "ready"
        assert recovered["error"]
        assert recovered["exports"] == {}
        assert recovered["settings"] == saved
        assert not {"previous_settings", "rebuild_from"}.intersection(recovered)
        assert not list(directory.glob(".edition-*"))
