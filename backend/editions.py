"""Publish a complete edition with a single, local undo point.

Source PDFs and caches stay in place. The potentially large asset and download
trees move by rename on the same filesystem. The atomic book.json update is
the commit point. A short journal also covers interruption between renames.
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
import zlib

from backend.storage import atomic_json, book_dir, read_book, save_book

_FILES = ("assets", "exports", "custom-cover.jpg", "metadata-scan.json",
          "metadata-scan-progress.json", "metadata-scan-result.json")
_JOURNAL = ".edition-swap.json"
_CUSTOM = {"upload", "openlibrary", "google"}


def stage(book):
    """Create an empty private workspace. The caller removes it in finally."""
    path = book_dir(book["id"]) / (".edition-next-" + uuid.uuid4().hex)
    path.mkdir()
    return path


def _revision(book):
    return book.get("extraction_revision") or "legacy"


def _history(directory, revision):
    if not re.fullmatch(r"[a-f0-9]{32}|legacy", revision):
        raise ValueError("The saved edition could not be identified.")
    return directory / (".edition-" + revision)


def revert_request(book, *, check_downloads=True):
    """Put the pre-rebuild fields back on a failed or interrupted job."""
    if "rebuild_from" in book:
        book.update(book.pop("rebuild_from"))
        if check_downloads:
            _check_downloads(book, book_dir(book["id"]))
    if book.get("previous_settings"):  # interrupted jobs from older Iqra versions
        book["settings"] = book.pop("previous_settings")
    return book


def recover_interrupted(book):
    """Clean up a dead worker's workspace, including pre-journal failures."""
    recover(book)
    keep = book.get("previous_edition", {}).get("extraction_revision")
    for path in book_dir(book["id"]).glob(".edition-*"):
        if path.name != f".edition-{keep}" and re.fullmatch(r"\.edition-(?:legacy|(?:next-)?[a-f0-9]{32})", path.name):
            shutil.rmtree(path, ignore_errors=True)


def exchanging(book):
    return (book_dir(book["id"]) / _JOURNAL).is_file()


def recover(book):
    """Finish a committed exchange or return each moved item to its owner."""
    directory = book_dir(book["id"])
    journal = directory / _JOURNAL
    if not journal.is_file():
        return
    transaction = json.loads(journal.read_text(encoding="utf-8"))
    outgoing = _history(directory, transaction["from"])
    incoming = _history(directory, transaction["to"])
    if _revision(book) == transaction["to"]:
        # book.json already points at the new files. Only the old checkpoint
        # or the consumed undo point still needs to be collected.
        previous = transaction.get("previous")
        if previous and previous != transaction["from"]:
            shutil.rmtree(_history(directory, previous), ignore_errors=True)
        if "previous_edition" not in book:
            shutil.rmtree(outgoing, ignore_errors=True)
    else:
        # A regular rebuild can discard the new files. During an interrupted
        # undo, return them to the previous edition so undo can be retried.
        for name in _FILES:
            old = outgoing / name
            live = directory / name
            if old.exists() or name not in transaction["original"]:
                if live.exists():
                    live.rename(incoming / name)
                if old.exists():
                    old.rename(live)
        shutil.rmtree(outgoing, ignore_errors=True)
    journal.unlink()
    if transaction.get("staged"):
        shutil.rmtree(incoming, ignore_errors=True)


def _exchange(current, candidate, staged, *, restoring=False):
    directory = book_dir(current["id"])
    old_id, new_id = _revision(current), _revision(candidate)
    outgoing = _history(directory, old_id)
    incoming = _history(directory, new_id)
    if current["id"] != candidate["id"] or new_id == old_id:
        raise ValueError("Choose a different edition of this book.")
    prior = current.get("previous_edition", {}).get("extraction_revision")
    outgoing.mkdir()
    try:
        if not restoring:
            staged.rename(incoming)
        if "previous_edition" in candidate:
            snapshot = dict(current, status="ready", stage="Ready to review", progress=100, error=None)
            snapshot.pop("previous_edition", None)
            atomic_json(outgoing / "book.json", snapshot)
        original = [name for name in _FILES if (directory / name).exists()]
        atomic_json(directory / _JOURNAL, {"from": old_id, "to": new_id, "original": original,
                                          "previous": prior, "staged": not restoring})
        for name in _FILES:
            if name in original:
                (directory / name).rename(outgoing / name)
            if (incoming / name).exists():
                (incoming / name).rename(directory / name)
        save_book(candidate)
    except Exception:
        if (directory / _JOURNAL).is_file():
            recover(read_book(current["id"]))
        else:
            shutil.rmtree(outgoing, ignore_errors=True)
            if not restoring and not staged.exists():
                shutil.rmtree(incoming, ignore_errors=True)
        raise
    recover(candidate)
    return candidate


def publish(book, candidate, staged):
    """Install staged assets and validated downloads. Retain one prior edition."""
    current = revert_request(book.copy(), check_downloads=False)
    if _revision(candidate) == _revision(current):
        candidate["extraction_revision"] = uuid.uuid4().hex
    candidate.pop("previous_edition", None)
    candidate.pop("rebuild_from", None)
    if current.get("chapters"):
        candidate["previous_edition"] = {
            "extraction_revision": _revision(current), "saved_at": current["updated_at"],
            "title": current["metadata"]["title"], "pages": current["stats"]["pages"],
            "chapters": len(current["chapters"]),
        }
    if not (staged / "assets").is_dir():
        raise ValueError("The new edition is missing its images.")
    if candidate.get("cover", {}).get("source") in _CUSTOM and not (staged / "custom-cover.jpg").exists():
        shutil.copyfile(book_dir(current["id"]) / "custom-cover.jpg", staged / "custom-cover.jpg")
    return _exchange(current, candidate, staged)


def restore(book):
    """Restore the saved chapter data and its matching files, consuming undo."""
    prior = book.get("previous_edition")
    if not prior:
        raise ValueError("There is no previous edition to restore.")
    saved = _history(book_dir(book["id"]), prior["extraction_revision"])
    candidate = json.loads((saved / "book.json").read_text(encoding="utf-8"))
    if candidate["id"] != book["id"] or _revision(candidate) != prior["extraction_revision"]:
        raise ValueError("The previous edition does not match this book.")
    cover = candidate.get("cover", {}).get("source")
    if cover in _CUSTOM and not (saved / "custom-cover.jpg").is_file():
        raise ValueError("The previous custom cover is missing.")
    if cover and cover != "none" and not (saved / "assets" / "cover.jpg").is_file():
        raise ValueError("The previous edition's cover is missing.")
    for chapter in candidate["chapters"]:
        for block in chapter["blocks"]:
            if block["type"] == "image" and not (saved / "assets" / block["src"]).is_file():
                raise ValueError("An image in the previous edition is missing.")
    _check_downloads(candidate, saved)
    return _exchange(book, candidate, saved, restoring=True)


def _check_downloads(candidate, saved):
    from backend.epub import validate_structure

    # A saved edit can invalidate links without deleting the old files.
    # Never infer downloads from files present in the directory.
    for fmt, filename in (("epub", "book.epub"), ("kepub", "book.kepub.epub")):
        if fmt not in candidate["exports"]:
            continue
        path = saved / "exports" / filename
        try:
            valid = path.is_file() and not validate_structure(path)
        except (OSError, RuntimeError, zlib.error):
            valid = False
        if not valid:
            candidate["exports"].pop(fmt)
            candidate["validation"] = {"status": "not_run", "engine": "", "messages": []}
