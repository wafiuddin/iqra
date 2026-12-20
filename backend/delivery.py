"""Coordinate optional folder copies without adding local paths to the book."""
from __future__ import annotations

from backend import ebook_folder
from backend.models import StrictModel
from backend.storage import read_book


class CopyRequest(StrictModel):
    updated_at: str
    revision: str


# Only report a copy for the exact edition that produced it. These summaries
# live for one server session and never travel with a book or its backup.
reports = {}
pending = set()


def automatic_revision(book):
    if book.get("sample"):
        return None
    try:
        return ebook_folder.auto_revision()
    except (ValueError, OSError):
        return None


def describe(book):
    if book["id"] in pending and book["status"] == "ready" and not book.get("error"):
        book.update(status="exporting", stage="Saving to your ebook folder", progress=99, exports={})
        return book
    version, report = reports.get(book["id"], (None, None))
    if version == book["updated_at"] and report:
        book["folder_copy"] = report
    return book


def copy(book, revision, *, automatic=False):
    result = ebook_folder.copy_book(book, automatic=automatic, revision=revision)
    if result:
        reports[book["id"]] = (book["updated_at"], dict(result, revision=revision))
    return result


def after_export(book, revision):
    if revision and book.get("status") == "ready" and book.get("exports") and not book.get("error"):
        try:
            copy(book, revision, automatic=True)
        except (ValueError, OSError):
            # Delivery is independent of EPUB validation. A disconnected drive
            # must leave good files available and the project ready to read.
            reports[book["id"]] = (book["updated_at"], {
                "revision": revision, "error": "Folder copy failed. Check Library settings and try Save to folder."
            })


def run(book_id, revision, job, *args):
    if not revision:
        return job(*args)
    # Hold this project through the ready transition at the very end of
    # the worker. Do not hold the general library lock during disk I/O.
    pending.add(book_id)
    try:
        result = job(*args)
        try:
            book = read_book(book_id)
        except (ValueError, OSError):
            return result
        after_export(book, revision)
        return result
    finally:
        pending.discard(book_id)
