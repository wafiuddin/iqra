"""Reader annotations stay separate from a project’s current conversion."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest

from backend import main, notebook, storage
from test_api import client, pdf_bytes, wait_book


QUOTE = "سَلام ڤاڬي"


def version(book, revision):
    return dict(updated_at=book["updated_at"], revision=revision)


def mark(book, revision=0, **options):
    return dict(version(book, revision), kind="passage", chapter_id="c", block_id="b",
                start=3, quote=QUOTE) | options


def read(client, url):
    response = client.get(url)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    return response.json()


def write(client, url, body, method="POST"):
    response = client.request(method, url, json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def saved(client):
    book = main.new_book("river.pdf", main.Settings(cover_page=None).model_dump())
    blocks = [
        dict(id="a", type="paragraph", source_page=1, source_end_page=2, text=f"{QUOTE} / {QUOTE}"),
        dict(id="b", type="paragraph", source_page=1, source_end_page=2, text=f"🌙 {QUOTE}."),
        dict(id="c", type="paragraph", source_page=3, text=QUOTE),
    ]
    book.update(status="ready", chapters=[dict(id="c", title="River", source_page=1, blocks=blocks)])
    book["stats"].update(pages=3, chapters=1)
    storage.save_book(book)
    return book, f"/api/books/{book['id']}/notebook"


def test_utf16_passage_with_repeated_words_and_its_own_bookmark(client, saved):
    book, url = saved
    directory = storage.book_dir(book["id"])
    original = (directory / "book.json").read_bytes()
    assert read(client, url) == {"revision": 0, "entries": []}
    assert not (directory / "notebook.json").exists()
    created = write(client, url, mark(book, note="  One\r\nTwo\t& <three>  "))
    entry, = created["entries"]
    # An earlier paragraph contains the same quote twice. Its ambiguity
    # must never shadow an intact, explicitly selected target.
    assert entry == dict(id=entry["id"], kind="passage", chapter_id="c", block_id="b",
                         chapter_title="River", page=1, end_page=2, side=None, start=3,
                         quote=QUOTE, note="One\nTwo & <three>",
                         target=dict(chapterId="c", blockId="b", start=3))
    assert created["revision"] == 1 and read(client, url) == created
    assert client.post(url, json=mark(book, 1, note="Other note")).status_code == 409
    pair = write(client, url, mark(book, 1, kind="bookmark", quote=""))
    assert pair["revision"] == 2 and pair["entries"][0] == entry
    bookmark = pair["entries"][1]
    assert bookmark["id"] != entry["id"] and bookmark["target"] == entry["target"]
    item = url + "/" + entry["id"]
    edited = write(client, item, dict(version(book, 2), note="Revised"), "PUT")
    assert edited == {"revision": 3, "entries": [dict(entry, note="Revised"), bookmark]}
    deleted = write(client, item, version(book, 3), "DELETE")
    assert deleted == {"revision": 4, "entries": [bookmark]} == read(client, url)
    assert (directory / "book.json").read_bytes() == original
    assert "target" not in json.loads((directory / "notebook.json").read_text())["entries"][0]
    assert client.delete(url.removesuffix("/notebook")).status_code == 204
    assert not directory.exists() and client.get(url).status_code == 404


def test_selection_must_be_exact_bounded_and_at_a_utf16_boundary(client, saved):
    book, url = saved
    for options in [
        dict(start=1, kind="bookmark", quote=""), dict(start=2), dict(start=999, kind="bookmark", quote=""),
        dict(start=-1), dict(start=True), dict(start="3"), dict(quote="سلام ڤاڬي"), dict(quote=" "),
        dict(quote=""), dict(quote=QUOTE + ". Next"), dict(kind="bookmark"), dict(kind="annotation"),
        dict(note="a\x00b"), dict(note="🌙" * 601), dict(note="x" * 1201), dict(target={}),
        dict(fingerprint="guess"), dict(page=1), dict(revision=True), dict(revision=-1),
    ]:
        assert client.post(url, json=mark(book) | options).status_code == 422, options
    for options in [dict(chapter_id="other"), dict(block_id="unknown")]:
        assert client.post(url, json=mark(book, **options)).status_code == 409
    assert read(client, url) == {"revision": 0, "entries": []}
    book["chapters"][0]["blocks"][1]["text"] = "🌙" * 901
    storage.save_book(book)
    assert client.post(url, json=mark(book, start=0, quote="🌙" * 901)).status_code == 422
    exact = write(client, url, mark(book, start=0, quote="🌙" * 900, note="🌙" * 600))
    assert exact["entries"][0]["target"]["start"] == 0


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_every_write_checks_both_versions_idle_state_and_entry_ownership(client, saved, method):
    book, url = saved
    created = write(client, url, mark(book))
    assert client.get(url, params={"updated_at": "stale"}).status_code == 409
    assert client.get(url, params={"updated_at": book["updated_at"]}).json() == created
    item = url if method == "POST" else url + "/" + created["entries"][0]["id"]
    payload = mark(book, 1, kind="bookmark", quote="") if method == "POST" else version(book, 1)
    if method == "PUT":
        assert client.put(item, json=payload).status_code == 422
        assert read(client, url) == created
        payload["note"] = "New"
    for key in ("revision", "updated_at"):
        incomplete = payload.copy()
        incomplete.pop(key)
        assert client.request(method, item, json=incomplete).status_code == 422
    assert client.request(method, item, json=dict(payload, revision=0)).status_code == 409
    assert client.request(method, item, json=dict(payload, updated_at="stale")).status_code == 409
    missing = item.replace(book["id"], "f" * 32)
    assert client.request(method, missing, json=payload).status_code == 404
    if method != "POST":
        assert client.request(method, url + "/" + "a" * 32, json=payload).status_code == 404
        assert client.request(method, item, json=dict(payload, quote="Changed")).status_code == 422
    for status in main.BUSY:
        book["status"] = status
        storage.save_book(book)
        assert client.request(method, item, json=dict(payload, **version(book, 1))).status_code == 409
    storage.save_book(dict(book, status="ready"))
    assert read(client, url) == created


def test_two_windows_cannot_overwrite_each_other_and_limit_allows_removal(client, saved, monkeypatch):
    book, url = saved
    monkeypatch.setattr(notebook, "LIMIT", 1)
    writes = [mark(book, note="One"), mark(book, kind="bookmark", quote="", note="Two")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda body: client.post(url, json=body), writes))
    assert sorted(r.status_code for r in responses) == [200, 409]
    index = next(i for i, r in enumerate(responses) if r.status_code == 200)
    winner = responses[index].json()
    assert read(client, url) == winner and winner["revision"] == 1
    other = writes[1 - index]
    assert client.post(url, json=dict(other, revision=1)).status_code == 409
    item = url + "/" + winner["entries"][0]["id"]
    assert write(client, item, version(book, 1), "DELETE") == {"revision": 2, "entries": []}
    assert write(client, url, dict(other, revision=2))["entries"][0]["note"] == other["note"]


def test_reflow_relinks_only_one_exact_occurrence_on_the_original_page_span(client, saved):
    book, url = saved
    write(client, url, mark(book, note="Morning"))
    entries = write(client, url, mark(book, 1, kind="bookmark", quote=""))["entries"]
    chapter = book["chapters"][0]
    chapter.update(id="new", title="Another title")
    first, original, different_page = chapter["blocks"]
    original.update(id="new-b", text=f"🌙🌙 {QUOTE}!")
    chapter["blocks"] = [original, different_page]
    details = url.removesuffix("/notebook")
    changed = client.put(details, json={"chapters": [chapter]}).raise_for_status().json()
    target = dict(chapterId="new", blockId="new-b", start=5)
    assert read(client, url) == dict(revision=2, entries=[
        dict(entries[0], target=target), dict(entries[1], target=None)])
    duplicate = mark(changed, 2, chapter_id="new", block_id="new-b", start=5)
    assert client.post(url, json=duplicate).status_code == 409
    for blocks in [
        [dict(original, text=f"{QUOTE} {QUOTE}")], [original, dict(first, text=QUOTE)],
        [dict(original, source_end_page=1)], [dict(original, text="سلام ڤاڬي")],
    ]:
        client.put(details, json={"chapters": [dict(chapter, blocks=blocks)]}).raise_for_status()
        assert read(client, url) == dict(revision=2, entries=[dict(e, target=None) for e in entries])

    # A new edition can assign the same IDs to entirely different words.
    chapter.update(id="c", blocks=[dict(original, id="b", text="A different opening.")])
    client.put(details, json={"chapters": [chapter]}).raise_for_status()
    assert read(client, url) == dict(revision=2, entries=[dict(e, target=None) for e in entries])


def test_unreadable_notebook_is_never_silently_replaced(client, saved):
    book, url = saved
    path = storage.book_dir(book["id"]) / "notebook.json"
    damaged = b'{"revision":4,"entries":[{"note":"keep my words"'
    path.write_bytes(damaged)
    for response in (client.get(url), client.post(url, json=mark(book))):
        assert response.status_code == 500
        assert "keep my words" not in response.text
    assert path.read_bytes() == damaged


def test_spread_bookmarks_follow_the_correct_half_across_turn_direction_changes(client, saved):
    book, url = saved
    chapter = book["chapters"][0]
    chapter["blocks"] = [dict(type="image", id=side, src=f"page-2-{side}.png", source_page=2)
                         for side in ("left", "right")]
    storage.save_book(book)
    for revision, side in enumerate(("left", "right")):
        marks = write(client, url, mark(book, revision, kind="bookmark", block_id=side, start=0, quote=""))
        assert marks["entries"][revision]["side"] == side
    chapter["blocks"].reverse()
    book["settings"]["page_direction"] = "rtl"
    storage.save_book(book)
    assert read(client, url) == marks
    # Reused identifiers on the opposite halves must never take a reader there.
    for block in chapter["blocks"]:
        block["id"] = "left" if block["id"] == "right" else "right"
    storage.save_book(book)
    assert all(entry["target"] is None for entry in read(client, url)["entries"])


def test_notebook_edits_survive_an_actual_rebuild_and_undo_without_changing_files(client):
    source = pdf_bytes()
    response = client.post("/api/books", files={"file": ("river.pdf", source)},
                           data={"settings": '{"cover_page":null,"ocr":"off"}'})
    book = wait_book(client, response.raise_for_status().json()["id"])
    path = "/api/books/" + book["id"]
    url = path + "/notebook"
    chapter, block = next((c, b) for c in book["chapters"] for b in c["blocks"]
                          if b["source_page"] == 1 and "survive" in b["text"])
    files = {link: client.get(link).raise_for_status().content for link in book["exports"].values()}
    assert files
    created = write(client, url, mark(book, chapter_id=chapter["id"], block_id=block["id"],
                                     start=block["text"].index("survive"), quote="survive"))
    entry, = created["entries"]
    assert client.get(path).json() == book
    assert {link: client.get(link).content for link in files} == files
    settings = dict(book["settings"], start_page=2)
    assert client.post(path + "/reprocess", json={"settings": settings}).status_code == 202
    rebuilt = wait_book(client, book["id"])
    assert read(client, url) == dict(revision=1, entries=[dict(entry, target=None)])
    item = url + "/" + entry["id"]
    assert client.put(item, json=dict(version(book, 1), note="Stale")).status_code == 409
    edited = write(client, item, dict(version(rebuilt, 1), note="Still here"), "PUT")
    assert edited == dict(revision=2, entries=[dict(entry, target=None, note="Still here")])
    assert client.get(path).json() == rebuilt
    restored = client.post(path + "/undo-rebuild").raise_for_status().json()
    assert restored["chapters"] == book["chapters"]
    assert read(client, url) == dict(revision=2, entries=[dict(entry, note="Still here")])
    assert client.get(path + "/source").content == source
    assert {link: client.get(link).content for link in files} == files


def test_only_the_requested_notebook_version_can_be_exported(client, saved, monkeypatch):
    from backend import notebook_export

    book, url = saved
    path = url + "/download/epub"
    assert client.post(path, json=version(book, 0)).status_code == 409
    created = write(client, url, mark(book, note="For later"))
    assert client.post(path, json=version(book, 0)).status_code == 409
    assert client.post(path, json={"revision": 1, "updated_at": "stale"}).status_code == 409
    assert client.post(url + "/download/other", json=version(book, 1)).status_code == 422
    assert client.post(path, json=dict(version(book, 1), entries=[])).status_code == 422

    def fail(*args):
        raise ValueError("A private passage should not appear in an error.")

    with monkeypatch.context() as local:
        local.setattr(notebook_export, "export_bytes", fail)
        response = client.post(path, json=version(book, 1))
        assert response.status_code == 422 and "private passage" not in response.text
    with main.notebook_writer:
        assert client.post(path, json=version(book, 1)).status_code == 409
    response = client.post(path, json=version(book, 1))
    assert response.status_code == 200 and response.content.startswith(b"PK")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"] == "application/epub+zip"
    assert 'filename="reading-notes.epub"' in response.headers["content-disposition"]
    assert read(client, url) == created
    assert storage.read_book(book["id"]) == book
