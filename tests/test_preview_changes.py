"""Propose improvements to a saved range without altering the working edition."""
from io import BytesIO
from time import monotonic
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import json
import subprocess
import threading

import pymupdf
import pytest
from PIL import Image

from backend import editions, page_retry, storage, worker
from test_api import client, wait_book


def journal(client, count=5, joins=False, **settings):
    with pymupdf.open() as pdf:
        for n in range(1, count + 1):
            page = pdf.new_page()
            if joins and n == 3:
                page.insert_text((48, 750), "We looked towards the west and caught sight of the")
            elif joins and n == 4:
                page.insert_text((48, 120), "tiny blue boat sailing on the sea.")
            else:
                page.insert_text((50, 170), f"Entry {n} describes the boats anchored along the shore.")
                page.insert_text((50, 280), f"A small lamp marked the jetty on day {n}.")
        data = pdf.tobytes()
    options = dict(cover_page=None, **settings)
    request = client.post("/api/books", files={"file": ("journal.pdf", data)},
                          data={"settings": json.dumps(options)})
    book = wait_book(client, request.raise_for_status().json()["id"])
    return "/api/books/" + book["id"], book, data


def rows(book, *pages):
    return [b for b in page_retry.blocks(book) if b["source_page"] in pages]


def preview(client, url, book, first, last):
    return client.post(url + "/preview-changes", json=dict(
        updated_at=book["updated_at"], start_page=first, end_page=last))


def stage_dirs(book):
    return list(storage.book_dir(book["id"]).glob(".edition-next-*"))


def downloads(client, book):
    return {fmt: client.get(href).raise_for_status().content for fmt, href in book["exports"].items()}


def measure(path, operation):
    sizes = []
    stop = threading.Event()

    def sample():
        while True:
            used = 0
            for directory in path.glob(".edition-next-*"):
                try:
                    for file in directory.rglob("*"):
                        if file.is_file():
                            used += file.stat().st_size
                except FileNotFoundError:
                    pass
            sizes.append(used)
            if stop.wait(.01):
                return

    thread = threading.Thread(target=sample)
    thread.start()
    start = monotonic()
    try:
        result = operation()
        return result, monotonic() - start, max(sizes or [0])
    finally:
        stop.set()
        thread.join()


def test_review_one_change_on_100_pages_and_restore_every_file(client):
    url, book, data = journal(client, 100)
    cover = BytesIO()
    Image.new("RGB", (100, 150), "purple").save(cover, format="JPEG")
    book = client.post(url + "/cover/upload", files={"file": ("art.jpg", cover.getvalue())}).raise_for_status().json()
    directory = storage.book_dir(book["id"])
    original_cover = (directory / "custom-cover.jpg").read_bytes()

    # A deliberate manual correction with a linked note shares the proposed
    # range with a misordered page. Both have the same word count as before.
    rows(book, 49)[0].update(text="Corrected harbour log.1", runs=[
        {"text": "Corrected harbour log.", "italic": True},
        {"text": "1", "superscript": True, "note_id": "note-49-1"}])
    book["chapters"][0]["blocks"].append(dict(type="footnote", source_page=49,
                                             id="note-49-1", text="1 Recorded in winter."))
    first, second = rows(book, 50)
    first["text"], second["text"] = second["text"], first["text"]
    book = client.put(url, json={"chapters": book["chapters"]}).raise_for_status().json()
    fmt = "both" if storage.tool_path("kepubify") else "epub"
    client.post(url + "/export", json={"format": fmt}).raise_for_status()
    book = wait_book(client, book["id"])
    saved = downloads(client, book)
    (response, seconds, peak) = measure(directory, lambda: preview(client, url, book, 49, 51))
    print(f"Preview took {seconds:.2f}s and used up to {peak} bytes of sampled staging files")
    proposal = response.raise_for_status().json()
    assert proposal["unchanged"] == [51] and not proposal["skipped"]
    assert [group["pages"] for group in proposal["groups"]] == [[49], [50]]
    assert proposal["groups"][0]["saved"] == rows(book, 49)
    assert proposal["groups"][1]["replacement"][0]["text"] == second["text"]
    assert client.get(url).json() == book and downloads(client, book) == saved
    token = url + "/preview-changes/" + proposal["token"]
    result, seconds, peak = measure(directory, lambda: client.post(token, json={"selected": [50]}))
    print(f"Apply took {seconds:.2f}s and used up to {peak} bytes of sampled staging files")
    changed = result.raise_for_status().json()
    assert changed["previous_edition"]["extraction_revision"] == book["extraction_revision"]
    assert changed["validation"]["status"] == "passed"
    assert changed["cover"] == book["cover"] and (directory / "custom-cover.jpg").read_bytes() == original_cover
    assert [b for b in page_retry.blocks(changed) if b["source_page"] != 50] == [
        b for b in page_retry.blocks(book) if b["source_page"] != 50]
    files = downloads(client, changed)
    assert files.keys() == saved.keys()
    for output in files.values():
        with ZipFile(BytesIO(output)) as archive:
            root = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            links = {a.get("href") for a in root.findall(".//{*}a")}
            assert {"#ref-note-49-1", "#note-49-1"} <= links
            assert any("Corrected harbour log." in "".join(e.itertext()) for e in root.findall(".//{*}em"))
            text = "".join(root.itertext())
            assert text.index(second["text"]) < text.index(first["text"])
    assert client.post(token, json={"selected": [49]}).status_code == 409
    assert not stage_dirs(book)
    restored = client.post(url + "/undo-rebuild").raise_for_status().json()
    assert restored["chapters"] == book["chapters"] and downloads(client, restored) == saved
    assert client.get(url + "/source").content == data
    assert (directory / "custom-cover.jpg").read_bytes() == original_cover


def test_bounds_expiry_and_competing_retries_leave_saved_book_and_existing_undo_intact(client, monkeypatch):
    from backend import change_preview
    import time

    url, book, _ = journal(client, start_page=2)
    fresh = preview(client, url, book, 2, 5).raise_for_status().json()
    assert fresh == dict(token="", updated_at=book["updated_at"], unchanged=[2, 3, 4, 5], skipped=[], groups=[])
    assert not stage_dirs(book)
    for start, end, status in [(2, 1, 422), (True, 2, 422), (2, 10, 422), (1, 3, 409), (2, 6, 409)]:
        assert preview(client, url, book, start, end).status_code == status
    path = url + "/preview-changes/"
    retry = url + "/page-retry/"
    req = dict(page=2, mode="facsimile", updated_at=book["updated_at"])
    one = client.post(retry.rstrip("/"), json=req).raise_for_status().json()
    original = downloads(client, book)
    updated = client.post(retry + one["token"]).raise_for_status().json()
    saved = downloads(client, updated)
    assert preview(client, url, book, 2, 5).status_code == 409

    def propose():
        return preview(client, url, updated, 2, 4).raise_for_status().json()["token"]

    first = propose()
    stale = propose()
    assert client.post(path + first, json={"selected": [2]}).status_code == 409
    assert client.post(retry + stale).status_code == 409
    separate = client.post(retry.rstrip("/"), json=dict(req, updated_at=updated["updated_at"])).raise_for_status().json()
    assert client.delete(path + separate["token"]).status_code == 409
    assert client.delete(retry + separate["token"]).status_code == 204
    assert client.delete(path + stale).status_code == 204
    assert not stage_dirs(book)
    for selected, status in [([2, 2], 409), ([3], 409), ([True], 422), ([], 422), (["2"], 422)]:
        assert client.post(path + propose(), json={"selected": selected}).status_code == status

    with monkeypatch.context() as patch:
        patch.setattr(change_preview, "LIFETIME", .05)
        expires = propose()
        deadline = time.monotonic() + 5
        while stage_dirs(book) and time.monotonic() < deadline:
            time.sleep(.05)
        assert not stage_dirs(book)
        assert client.post(path + expires, json={"selected": [2]}).status_code == 409

    # A proposal orphaned at server shutdown must also disappear on restart.
    orphan = propose()
    editions.recover_interrupted(storage.read_book(book["id"]))
    assert client.delete(path + orphan).status_code == 409
    assert not stage_dirs(book)

    with monkeypatch.context() as patch:
        def interrupted(*args):
            raise subprocess.TimeoutExpired("preview", 300)
        patch.setattr(page_retry, "_read_range", interrupted)
        assert preview(client, url, updated, 2, 4).status_code == 409
        assert not stage_dirs(book)
    with monkeypatch.context() as patch:
        def failed_validation(candidate, directory, fmt):
            assert (directory / "assets" / "source-2.jpg").is_file()
            raise ValueError("Rejected replacement")
        patch.setattr(worker, "prepare_exports", failed_validation)
        assert client.post(path + propose(), json={"selected": [2]}).status_code == 409
        assert not stage_dirs(book)
    assert client.get(url).json() == updated and downloads(client, updated) == saved
    stale = propose()
    changed = client.put(url, json={"metadata": dict(updated["metadata"], title="My edition")}).json()
    response = client.post(path + stale, json={"selected": [2]})
    assert response.status_code == 409 and "changed" in response.json()["detail"]
    assert client.get(url).json() == changed and not stage_dirs(book)
    restored = client.post(url + "/undo-rebuild").raise_for_status().json()
    assert downloads(client, restored) == original and restored["chapters"] == book["chapters"]


def test_legacy_replay_recovers_join_and_requires_explicit_confirmation(client):
    url, book, _ = journal(client, joins=True)
    book.pop("source_spans")
    merged = rows(book, 3)[0]
    assert merged.pop("source_end_page") == 4
    merged["text"] = "Edited sentence."
    storage.save_book(book)

    def propose():
        report = preview(client, url, book, 4, 4).raise_for_status().json()
        group, = report["groups"]
        assert group["pages"] == [3, 4] and group["uncertain_pages"] == [3]
        assert group["saved"] == [merged]
        assert group["replacement"][0]["text"].endswith("tiny blue boat sailing on the sea.")
        return url + "/preview-changes/" + report["token"]

    rejected = client.post(propose(), json={"selected": [3]})
    assert rejected.status_code == 409 and "confirm" in rejected.json()["detail"]
    assert client.get(url).json() == book
    accepted = client.post(propose(), json={"selected": [3], "confirm_boundaries": True}).raise_for_status().json()
    assert rows(accepted, 3)[0]["source_end_page"] == 4
    assert not accepted.get("source_spans")
    assert rows(accepted, 1, 2, 5) == rows(book, 1, 2, 5)


def test_image_bytes_checked_and_only_selected_assets_publish_together(client):
    url, book, _ = journal(client, count=4, mode="facsimile")
    folder = storage.book_dir(book["id"]) / "assets"
    originals = {}
    for n in (1, 2, 3, 4):
        target = folder / rows(book, n)[0]["src"]
        originals[n] = target.read_bytes()
        if n != 4:
            Image.new("RGB", (90, 140), "white").save(target)
    preserved = (folder / rows(book, 2)[0]["src"]).read_bytes()
    report = preview(client, url, book, 1, 4).raise_for_status().json()
    assert report["unchanged"] == [4]
    assert [g["pages"] for g in report["groups"]] == [[1], [2], [3]]
    for group in report["groups"]:
        assert group["images"][group["replacement"][0]["src"]].startswith("data:image/jpeg;base64,")
    action = url + "/preview-changes/" + report["token"]
    accepted = client.post(action, json={"selected": [3, 1]}).raise_for_status().json()
    assert rows(book, 2, 4) == rows(accepted, 2, 4)
    for output in downloads(client, accepted).values():
        with ZipFile(BytesIO(output)) as archive:
            for n in (1, 2, 3, 4):
                name = rows(accepted, n)[0]["src"]
                expected = preserved if n == 2 else originals[n]
                assert (folder / name).read_bytes() == archive.read("EPUB/images/" + name) == expected


def test_preview_will_not_join_a_manual_chapter_split_or_discard_missing_text(client, monkeypatch):
    url, book, _ = journal(client)
    chapter = book["chapters"][0]
    chapter["blocks"] = rows(book, 1)[:1]
    # Make only the first page span two independent chapter IDs.
    old = client.get(url).json()
    moved = page_retry.blocks(old)[1:]
    book["chapters"].insert(1, dict(id="custom", title="A new chapter", source_page=1, blocks=moved))
    book = client.put(url, json={"chapters": book["chapters"]}).raise_for_status().json()
    replay = page_retry._read_range

    def lost_page(*args):
        result = replay(*args)
        for chapter in result["chapters"]:
            chapter["blocks"] = [b for b in chapter["blocks"] if b["source_page"] != 2]
        return result

    monkeypatch.setattr(page_retry, "_read_range", lost_page)
    report = preview(client, url, book, 1, 3).raise_for_status().json()
    assert [s["pages"] for s in report["skipped"]] == [[1], [2]]
    assert "chapter split" in report["skipped"][0]["reason"]
    assert "every page" in report["skipped"][1]["reason"]
    assert report["unchanged"] == [3]
    assert not report["token"] and not stage_dirs(book)
    assert client.get(url).json() == book
