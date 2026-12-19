"""Stage a single batch import off the server thread.

Only the server publishes the staged result. Cancellation and publication
can therefore make one final decision under the same lock, even if the worker
has just finished both downloads.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from backend import editions
from backend.storage import ROOT, atomic_json, book_dir, read_book, save_book, tool_path


def stopped(book, error=None):
    cancelled = error is None
    book.update(batch_status="cancelled" if cancelled else "failed",
                status="error", stage="Cancelled" if cancelled else "Import stopped",
                error="You cancelled this import. Retry when ready." if cancelled else error, progress=0)
    save_book(book)
    return book


class Import:
    def __init__(self, book):
        self.book = book.copy()
        self.cancelled = threading.Event()
        self.staged = None

    def progress(self, book):
        if self.staged is None or book.get("batch_status") != "pending":
            return
        try:
            state = json.loads((self.staged / "progress.json").read_text(encoding="utf-8"))
            book.update({key: state[key] for key in ("progress", "stage") if key in state})
            if state.get("status") == "exporting":
                book["status"] = "exporting"
        except (OSError, ValueError):
            pass

    def prepare(self):
        if self.cancelled.is_set():
            return None
        book_id = self.book["id"]
        self.staged = editions.stage(self.book)
        self.book.update(status="processing", stage="Reading your PDF", progress=4)
        save_book(self.book)
        with (book_dir(book_id) / "job.log").open("a") as log:
            command = [sys.executable, "-m", "backend.batch", book_id, str(self.staged)]
            with subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log, start_new_session=True) as process:
                deadline = time.monotonic() + 7200
                while process.poll() is None:
                    if self.cancelled.wait(0.15):
                        _stop_group(process)
                        return None
                    if time.monotonic() >= deadline:
                        _stop_group(process)
                        raise ValueError("The import timed out. Try a smaller page range.")
                if process.returncode:
                    raise ValueError("The import stopped unexpectedly. Check the PDF and retry.")
        result = json.loads((self.staged / "result.json").read_text(encoding="utf-8"))
        if "failure" in result:
            raise ValueError(result["failure"])
        return result

    def finish(self, candidate, failure):
        if self.cancelled.is_set():
            return stopped(self.book)
        if failure is not None:
            return stopped(self.book, failure)
        try:
            return editions.publish(self.book, candidate, self.staged)
        except (ValueError, OSError):
            current = read_book(self.book["id"])
            editions.recover_interrupted(current)
            if current.get("batch_status") == "complete":
                return current
            return stopped(self.book, "Could not save this book. Check available disk space and retry.")


def _stop_group(process):
    """Include any OCR, EPUBCheck and kepubify children of this worker only."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass


def _prepare(book_id, staged):
    from backend.worker import _extract_candidate, prepare_exports

    progress_path = staged / "progress.json"
    candidate = _extract_candidate(read_book(book_id), staged / "assets", progress_path=progress_path)

    def progress(state):
        atomic_json(progress_path, {"status": "exporting", "progress": state["progress"], "stage": state["stage"]})

    try:
        prepare_exports(candidate, staged, "both" if tool_path("kepubify") else "epub", progress)
    except ValueError as exc:
        # Keep editable chapters and any successful EPUB on a partial export.
        candidate.update(status="ready", stage="Needs your attention", error=str(exc), progress=0)
    candidate["batch_status"] = "complete"
    return candidate


if __name__ == "__main__":
    staged = Path(sys.argv[2])
    try:
        result = _prepare(sys.argv[1], staged)
    except ValueError as exc:
        result = {"failure": str(exc)}
    atomic_json(staged / "result.json", result)
