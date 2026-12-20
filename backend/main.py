from __future__ import annotations

import asyncio
import json
import fcntl
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import (batch, change_preview, collection, covers, delivery, ebook_folder, editions,
                     line_review, notebook, page_retry, portable, screens, shelves)
from backend.demo import SAMPLES
from backend.models import BookUpdate, CoverSearch, CoverSelection, ExportRequest, Metadata, PageRetry, Reprocess, Settings
from backend.storage import (BOOKS, ROOT, atomic_bytes, atomic_json, automatic_ocr_languages,
                             book_dir, epubcheck_paths, now, ocr_languages, read_book,
                             save_book, tool_path)

MAX_UPLOAD = 100 * 1024 * 1024
MAX_COVER_UPLOAD = 8 * 1024 * 1024
BUSY = {"queued", "processing", "exporting"}
EXTRACTION_SETTINGS = {"mode", "remove_headers", "dehyphenate", "detect_chapters", "include_images", "ocr", "ocr_language", "start_page", "end_page", "cover_page"}
pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="iqra-job")
metadata_scan_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="iqra-metadata")
lock = threading.RLock()
jobs = {}
batch_jobs = {}
retrying = set()
SCAN_ACTIVE = {"queued", "processing"}


@asynccontextmanager
async def lifespan(app):
    BOOKS.mkdir(parents=True, exist_ok=True)
    with (BOOKS.parent / "server.lock").open("a") as server_lock:
        try:
            fcntl.flock(server_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Iqra is already running for this library. Open http://127.0.0.1:8787")
        try:
            portable.cleanup()
            for path in BOOKS.glob("*/book.json"):
                try:
                    book = json.loads(path.read_text())
                    if book["id"] != path.parent.name:
                        continue
                    editions.recover_interrupted(book)
                    if book.get("batch_status") == "pending":
                        batch.stopped(book, "The app stopped during import. Retry to continue.")
                        continue
                    if book.get("status") in BUSY:
                        editions.revert_request(book)
                        book.update(status="ready" if book.get("chapters") else "error", stage="Interrupted", error="The app stopped during processing. Reprocess this book to resume.", progress=0)
                        save_book(book)
                except (KeyError, TypeError, ValueError, OSError):
                    continue
            recover_metadata_scans()
            yield
        finally:
            fcntl.flock(server_lock, fcntl.LOCK_UN)


app = FastAPI(title="Iqra", description="Turn your PDFs into books for your e-reader", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])


@app.middleware("http")
async def local_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
        parsed = urlparse(origin)
        if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.port not in {8787, 5173}:
            return JSONResponse({"detail": "This local app only accepts changes from its own browser window."}, status_code=403)
    length = request.headers.get("content-length")
    limit = MAX_UPLOAD + 1024 * 1024 if request.url.path == "/api/books" and request.method == "POST" else 32 * 1024 * 1024
    if request.url.path == "/api/restore":
        limit = portable.MAX_ARCHIVE + 1024 * 1024
        if length and length.isdigit() and int(length) > limit:
            return JSONResponse({"detail": "Backups can be up to 512 MB."}, status_code=413)
    if length and length.isdigit() and int(length) > limit:
        return JSONResponse({"detail": "This request is too large. PDFs can be up to 100 MB."}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    messages = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
    return JSONResponse({"detail": "; ".join(messages)}, status_code=422)


def get_book(book_id):
    try:
        return read_book(book_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Book not found.")


def require_idle(book):
    if (book["status"] in BUSY or book["id"] in retrying or book["id"] in delivery.pending
            or editions.exchanging(book)):
        raise HTTPException(409, "This book is being processed. Wait for it to finish.")


def metadata_scan_state(book_id):
    directory = book_dir(book_id)
    try:
        state = json.loads((directory / "metadata-scan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "idle", "stage": "", "progress": 0, "pages_scanned": 0, "total_pages": 0}
    if state.get("status") == "processing":
        try:
            progress = json.loads((directory / "metadata-scan-progress.json").read_text(encoding="utf-8"))
            state.update({key: progress[key] for key in ("stage", "progress", "pages_scanned", "total_pages") if key in progress})
        except (OSError, ValueError):
            pass
    return state


def require_no_metadata_scan(book_id):
    if metadata_scan_state(book_id)["status"] in SCAN_ACTIVE:
        raise HTTPException(409, "Book details are being scanned. Wait for the search to finish.")


def recover_metadata_scans():
    for path in BOOKS.glob("*/metadata-scan.json"):
        try:
            state = metadata_scan_state(path.parent.name)
            if state["status"] in SCAN_ACTIVE:
                state.update(status="error", stage="Search interrupted", error="The app stopped during the search. Select Detect from PDF to try again.")
                atomic_json(path, state)
        except (OSError, ValueError):
            continue


def reserve_metadata_scan(book):
    directory = book_dir(book["id"])
    for filename in ("metadata-scan-progress.json", "metadata-scan-result.json"):
        (directory / filename).unlink(missing_ok=True)
    state = {"status": "queued", "stage": "Waiting to search the PDF", "progress": 0, "pages_scanned": 0,
             "total_pages": book.get("stats", {}).get("total_pages", book.get("stats", {}).get("pages", 0))}
    atomic_json(directory / "metadata-scan.json", state)
    return state


def run_metadata_scan(book_id):
    directory = book_dir(book_id)
    with lock:
        book = get_book(book_id)
        state = metadata_scan_state(book_id)
        state.update(status="processing", stage="Searching the PDF")
        atomic_json(directory / "metadata-scan.json", state)
    script = ("import json,sys; from pathlib import Path; from backend.metadata import detect_pdf_metadata; "
              "from backend.storage import atomic_json; "
              "result=detect_pdf_metadata(sys.argv[1],json.loads(sys.argv[2]),sys.argv[3],progress_path=sys.argv[4]); "
              "atomic_json(Path(sys.argv[5]),result)")
    try:
        # MuPDF runs in a separate process; the UI can poll and keep editing meanwhile.
        with (directory / "metadata-scan.log").open("w") as log:
            subprocess.run([sys.executable, "-c", script, str(directory / "source.pdf"), json.dumps(book["settings"]),
                            book["filename"], str(directory / "metadata-scan-progress.json"),
                            str(directory / "metadata-scan-result.json")], cwd=str(ROOT),
                           stdout=log, stderr=log, check=True, timeout=210)
        detected = json.loads((directory / "metadata-scan-result.json").read_text(encoding="utf-8"))
        search = detected.get("search", {})
        with lock:
            current = get_book(book_id)
            # Merge only evidence into the latest book; preserve edits made during the scan.
            current["metadata_detection"] = detected
            save_book(current)
            state.update(status="ready", stage="Search complete", progress=100, result=detected,
                         pages_scanned=search.get("pages_scanned", 0), total_pages=search.get("total_pages", state["total_pages"]))
            atomic_json(directory / "metadata-scan.json", state)
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        message = ("Searching this PDF took too long. Try again or enter the book details manually." if isinstance(exc, subprocess.TimeoutExpired)
                   else "Could not read book details from this PDF. Try again or enter them manually.")
        with lock:
            state = metadata_scan_state(book_id)
            state.update(status="error", stage="Search stopped", error=message)
            atomic_json(directory / "metadata-scan.json", state)
    return state


def run_job(book_id, action, *args):
    directory = book_dir(book_id)
    try:
        with (directory / "job.log").open("a") as log:
            completed = subprocess.run([sys.executable, "-m", "backend.worker", book_id, action, *args], cwd=str(ROOT), stdout=log, stderr=log, timeout=7200)
        if completed.returncode:
            with lock:
                try:
                    book = read_book(book_id)
                except FileNotFoundError:
                    return
                if editions.exchanging(book):
                    editions.recover(book)
                if book["status"] in BUSY:
                    raise RuntimeError("The conversion process stopped. Try a smaller page range.")
    except Exception as exc:
        with lock:
            # The worker may publish ready just before exiting, allowing the
            # reader to delete the book. Never recreate a deleted project.
            try:
                book = read_book(book_id)
            except FileNotFoundError:
                return
            editions.recover_interrupted(book)
            editions.revert_request(book)
            book.update(status="ready" if book.get("chapters") else "error", error=str(exc), stage="Needs your attention", progress=0)
            save_book(book)
    finally:
        with lock:
            jobs.pop(book_id, None)


def run_batch(task):
    book_id = task.book["id"]
    candidate = failure = None
    try:
        candidate = task.prepare()
    except Exception as exc:
        failure = str(exc) if isinstance(exc, ValueError) else "Could not import this book. Check available disk space and retry."
    try:
        with lock:
            try:
                return task.finish(candidate, failure)
            finally:
                batch_jobs.pop(book_id, None)
                jobs.pop(book_id, None)
    finally:
        if task.staged:
            shutil.rmtree(task.staged, ignore_errors=True)


def enqueue(book, action, *args):
    book.update(status="queued" if action == "extract" else "exporting", stage="Waiting to process" if action == "extract" else "Preparing export", progress=0, error=None)
    save_book(book)
    revision = delivery.automatic_revision(book)
    if book.get("batch_status") == "pending":
        task = batch_jobs[book["id"]] = batch.Import(book)
        jobs[book["id"]] = pool.submit(delivery.run, book["id"], revision, run_batch, task)
    else:
        jobs[book["id"]] = pool.submit(delivery.run, book["id"], revision, run_job, book["id"], action, *args)
    return book


def new_book(filename, settings):
    id_ = uuid.uuid4().hex
    directory = book_dir(id_)
    directory.mkdir(parents=True)
    return {"id": id_, "filename": filename, "status": "queued", "stage": "Waiting to process", "progress": 0,
            "created_at": now(), "updated_at": now(), "metadata": Metadata(title=Path(filename).stem[:500] or "Untitled book").model_dump(),
            "settings": settings, "stats": {"pages": 0, "words": 0, "chapters": 0, "images": 0, "ocr_pages": 0, "preserved_pages": 0},
            "cover": {"source": "pdf", "page": settings["cover_page"]} if settings.get("cover_page") else {"source": "none"},
            "warnings": [], "chapters": [], "exports": {}, "validation": {"status": "not_run", "engine": "", "messages": []}, "error": None}


@app.get("/api/health")
def health():
    languages = ocr_languages()
    return {"status": "ok", "app": "Iqra", "kepubify": bool(tool_path("kepubify")),
            "ocr": bool(languages), "ocr_languages": languages,
            "ocr_auto_languages": automatic_ocr_languages(languages), "epubcheck": bool(epubcheck_paths())}


@app.get("/api/library/folder")
def folder_settings():
    try:
        return ebook_folder.settings()
    except (ValueError, OSError):
        raise HTTPException(409, "Could not read the ebook folder settings.")


@app.put("/api/library/folder")
def set_folder(request: ebook_folder.Preferences):
    try:
        result = ebook_folder.configure(request)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except OSError:
        raise HTTPException(409, "Could not save the ebook folder. Check its permissions.")
    delivery.reports.clear()
    return result


@app.post("/api/library/folder/choose")
def choose_folder():
    try:
        return ebook_folder.choose()
    except (ValueError, OSError, subprocess.SubprocessError):
        raise HTTPException(409, "Could not open the folder picker. You can enter the folder path instead.")


@app.post("/api/books/{book_id}/save-copy")
def save_copy(book_id: str, request: delivery.CopyRequest):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        if request.updated_at != book["updated_at"]:
            raise HTTPException(409, "This edition has changed. Reopen it to save the latest files.")
        retrying.add(book_id)
    try:
        result = delivery.copy(book, request.revision)
        if not result:
            raise HTTPException(409, "Export your chosen format before saving a copy.")
        return result
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except OSError:
        raise HTTPException(409, "Could not save a copy. Check available space and folder permissions.")
    finally:
        with lock:
            retrying.discard(book_id)


@app.put("/api/books/{book_id}/shelf")
def organize_book(book_id: str, request: shelves.Membership):
    with lock:
        get_book(book_id)
        try:
            return shelves.save(book_id, request)
        except ValueError:
            raise HTTPException(409, "Your shelf changed. Refresh the library and try again.")
        except OSError:
            raise HTTPException(409, "Could not save this book’s place on the shelf.")


@app.get("/api/library/usage")
def library_usage():
    return collection.usage()


@app.post("/api/library/download")
def download_bundle(request: collection.Bundle):
    with lock:
        books = []
        for key in dict.fromkeys(request.ids):
            book = get_book(key)
            if key not in retrying and not editions.exchanging(book) and collection.eligible(book, request.format):
                books.append(book)
        keys = {book["id"] for book in books}
        retrying.update(keys)
    try:
        stream = collection.package(books, request.format)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except OSError:
        raise HTTPException(409, "Could not prepare the download. Check available disk space.")
    finally:
        with lock:
            retrying.difference_update(keys)
    return StreamingResponse(iter(lambda: stream.read(1024 * 1024), b""), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="iqra-{request.format}.zip"'},
                             background=BackgroundTask(stream.close))


@app.get("/api/books/{book_id}/backup")
def backup_book(book_id: str):
    path = retry_action(book_id, portable.backup)
    return FileResponse(path, media_type="application/zip", filename="book.iqra.zip",
                        background=BackgroundTask(path.unlink, missing_ok=True))


@app.post("/api/restore", status_code=201)
def restore_book(file: UploadFile = File(...)):
    try:
        return pool.submit(portable.restore, file.file).result()
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/books")
def library():
    result = []
    for path in BOOKS.glob("*/book.json"):
        try:
            book = json.loads(path.read_text(encoding="utf-8"))
            book.pop("chapters", None)
            book.pop("rebuild_from", None)
            if task := batch_jobs.get(book.get("id")):
                task.progress(book)
            try:
                membership = shelves.read(book["id"])
                if membership:
                    book["shelf"] = membership
            except (OSError, ValueError):
                pass  # Organization data must never hide a readable book.
            result.append(delivery.describe(book))
        except (OSError, ValueError, KeyError):
            continue
    return sorted(result, key=lambda book: book.get("created_at", ""), reverse=True)


@app.post("/api/books", status_code=202)
async def upload(file: UploadFile = File(...), settings: str = Form("{}"), batch_id: Optional[uuid.UUID] = None):
    filename = Path((file.filename or "book.pdf").replace("\\", "/")).name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Choose a PDF file.")
    try:
        options = Settings(**json.loads(settings)).model_dump()
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, f"Invalid conversion settings: {exc}")
    book = new_book(filename[:250], options)
    if batch_id:
        book.update(batch_id=str(batch_id), batch_status="pending")
    directory = book_dir(book["id"])
    size = 0
    try:
        with (directory / "source.pdf").open("wb") as stream:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                if size == 0 and b"%PDF-" not in chunk[:1024]:
                    raise HTTPException(400, "This file does not contain a valid PDF header.")
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Choose a PDF smaller than 100 MB.")
                stream.write(chunk)
        if not size:
            raise HTTPException(400, "This file is empty.")
        with lock:
            return enqueue(book, "extract", "auto-export")
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    finally:
        await file.close()


@app.post("/api/books/{book_id}/cancel")
def cancel_import(book_id: str):
    with lock:
        book = get_book(book_id)
        task = batch_jobs.get(book_id)
        if not task or book.get("batch_status") != "pending":
            raise HTTPException(409, "Only a pending batch import can be cancelled.")
        task.cancelled.set()
        future = jobs[book_id]
        if future.cancel():
            batch_jobs.pop(book_id)
            jobs.pop(book_id)
            return batch.stopped(book)
    # The conversion thread needs the lock to publish the final status.
    return future.result()


@app.post("/api/books/{book_id}/retry", status_code=202)
def retry_import(book_id: str):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        if book.get("batch_status") not in {"failed", "cancelled"} or book["chapters"]:
            raise HTTPException(409, "Only an incomplete batch import can be retried.")
        if not (book_dir(book_id) / "source.pdf").is_file():
            raise HTTPException(409, "The original PDF is missing. Choose it again.")
        book["batch_status"] = "pending"
        return enqueue(book, "extract", "auto-export")


@app.post("/api/demo", status_code=202)
def demo(sample: str = "moon"):
    if sample not in SAMPLES:
        raise HTTPException(422, "Choose a sample from the library.")
    # Generate the fixture in its own process, just like other MuPDF work.
    book = new_book(SAMPLES[sample].title + ".pdf", Settings().model_dump())
    book["sample"] = sample
    directory = book_dir(book["id"])
    try:
        subprocess.run([sys.executable, "-c", "from backend.demo import create_demo_pdf; import sys; create_demo_pdf(*sys.argv[1:])",
                        str(directory / "source.pdf"), sample], cwd=str(ROOT), check=True, timeout=30, capture_output=True)
    except (subprocess.SubprocessError, OSError):
        shutil.rmtree(directory, ignore_errors=True)
        raise HTTPException(500, "Could not create the sample book.")
    with lock:
        return enqueue(book, "extract", "auto-export")


@app.get("/api/books/{book_id}")
def book_detail(book_id: str):
    book = get_book(book_id)
    book.pop("rebuild_from", None)
    if task := batch_jobs.get(book_id):
        task.progress(book)
        return delivery.describe(book)
    if editions.exchanging(book):
        book.update(status="processing", stage="Saving your edition", progress=99, exports={})
        return book
    if book["status"] == "processing":
        progress = book_dir(book_id) / "progress.json"
        if progress.is_file():
            try:
                state = json.loads(progress.read_text())
                book.update({key: state[key] for key in ("progress", "stage") if key in state})
            except (ValueError, OSError):
                pass
    return delivery.describe(book)


@app.exception_handler(covers.CoverError)
async def cover_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


def invalidate_exports(book):
    book.update(exports={}, validation={"status": "not_run", "engine": "", "messages": []})


def cover_search_cache(book_id):
    try:
        cached = json.loads((book_dir(book_id) / "cover-search.json").read_text(encoding="utf-8"))
        # Earlier caches can contain removed catalog providers. Saved cover pixels
        # remain independent of this disposable search cache.
        return cached if isinstance(cached, dict) and cached.get("version") == 3 else {}
    except (OSError, ValueError):
        return {}


def cover_candidate(book_id, cover_id):
    get_book(book_id)
    cached = cover_search_cache(book_id)
    key = str(cover_id)
    candidate = next((c for c in cached.get("candidates", [])
                      if c.get("source", "openlibrary") == "openlibrary"
                      and (c.get("candidate_id") == key or str(c.get("cover_id", "")) == key)), None)
    if candidate is None:
        raise HTTPException(404, "Search for covers first, then choose one of the suggestions.")
    return candidate


def cached_cover_bytes(book_id, cover_id, size):
    with lock:
        candidate = cover_candidate(book_id, cover_id)
        key = candidate.get("candidate_id", f"openlibrary:{candidate.get('cover_id', '')}")
        if not re.fullmatch(r"openlibrary:[0-9]{1,12}", key):
            raise HTTPException(422, "This cover suggestion is invalid. Search again.")
        path = book_dir(book_id) / ".cover-cache" / f"{key.replace(':', '-')}-{size}.jpg"
        if path.is_file():
            return path.read_bytes()
    image = covers.fetch_candidate(candidate, size)
    with lock:
        # A book may have been deleted or a new search started while downloading.
        cover_candidate(book_id, cover_id)
        atomic_bytes(path, image)
    return image


@app.post("/api/books/{book_id}/detect-metadata")
def detect_metadata(book_id: str):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        reserve_metadata_scan(book)
    state = run_metadata_scan(book_id)
    if state["status"] == "error":
        raise HTTPException(422, state["error"])
    return state["result"]


@app.get("/api/books/{book_id}/metadata-scan")
def get_metadata_scan(book_id: str):
    get_book(book_id)
    return metadata_scan_state(book_id)


@app.post("/api/books/{book_id}/metadata-scan", status_code=202)
def start_metadata_scan(book_id: str):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        state = metadata_scan_state(book_id)
        if state["status"] in SCAN_ACTIVE:
            return state
        state = reserve_metadata_scan(book)
        metadata_scan_pool.submit(run_metadata_scan, book_id)
        return state


@app.post("/api/books/{book_id}/cover-search")
def search_book_covers(book_id: str, request: CoverSearch):
    query = {"title": request.title, "author": request.author}
    with lock:
        require_idle(get_book(book_id))
        cached = cover_search_cache(book_id)
        if cached.get("query") == query and time.time() - cached.get("timestamp", 0) < 6 * 3600:
            return cached["response"]
    response = covers.search_cover_suggestions(request.title, request.author)
    candidates = response["candidates"]
    for candidate in candidates:
        key = candidate.get("candidate_id", str(candidate.get("cover_id", "")))
        candidate["thumbnail_url"] = f"/api/books/{book_id}/cover-candidates/{quote(key, safe='')}"
    if not candidates:
        response["message"] = "No Open Library covers found. Try Google Images or upload a cover."
    with lock:
        get_book(book_id)
        atomic_json(book_dir(book_id) / "cover-search.json", {"version": 3, "query": query, "timestamp": time.time(), "response": response, "candidates": candidates})
    return response


@app.get("/api/books/{book_id}/cover-candidates/{cover_id}")
def preview_cover(book_id: str, cover_id: str):
    return Response(content=cached_cover_bytes(book_id, cover_id, "M"), media_type="image/jpeg")


@app.post("/api/books/{book_id}/cover")
def choose_cover(book_id: str, request: CoverSelection):
    key = request.candidate_id or request.cover_id
    with lock:
        require_idle(get_book(book_id))
        candidate = cover_candidate(book_id, key)
    pixels = cached_cover_bytes(book_id, key, "L")
    with lock:
        book = get_book(book_id)
        require_idle(book)
        cover_candidate(book_id, key)
        directory = book_dir(book_id)
        assets = directory / "assets"
        original = assets / "cover.jpg"
        # Legacy books did not keep a separate PDF cover. Preserve it before replacing it.
        if book.get("cover", {}).get("source", "pdf") == "pdf" and original.is_file():
            atomic_bytes(assets / "pdf-cover.jpg", original.read_bytes())
        atomic_bytes(directory / "custom-cover.jpg", pixels)
        atomic_bytes(original, pixels)
        book["cover"] = {"source": candidate.get("source", "openlibrary"), "title": candidate["title"],
                         "author": candidate["author"], "source_url": candidate["source_url"]}
        for name in ("cover_id", "candidate_id"):
            if name in candidate:
                book["cover"][name] = candidate[name]
        invalidate_exports(book)
        save_book(book)
        return book


@app.post("/api/books/{book_id}/cover/upload")
async def upload_cover(book_id: str, file: UploadFile = File(...)):
    try:
        with lock:
            require_idle(get_book(book_id))
        data = bytearray()
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > MAX_COVER_UPLOAD:
                raise HTTPException(413, "Choose a cover image smaller than 8 MB.")
        pixels = covers.normalize_cover(bytes(data), file.content_type or "application/octet-stream")
        with lock:
            book = get_book(book_id)
            require_idle(book)
            directory = book_dir(book_id)
            assets = directory / "assets"
            original = assets / "cover.jpg"
            if book.get("cover", {}).get("source", "pdf") == "pdf" and original.is_file():
                atomic_bytes(assets / "pdf-cover.jpg", original.read_bytes())
            atomic_bytes(directory / "custom-cover.jpg", pixels)
            atomic_bytes(original, pixels)
            filename = Path((file.filename or "cover.jpg").replace("\\", "/")).name[:250]
            book["cover"] = {"source": "upload", "filename": filename}
            invalidate_exports(book)
            save_book(book)
            return book
    finally:
        await file.close()


@app.post("/api/books/{book_id}/cover/reset")
def restore_pdf_cover(book_id: str):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        directory = book_dir(book_id)
        assets = directory / "assets"
        page = book["settings"].get("cover_page")
        if page:
            backup = assets / "pdf-cover.jpg"
            if backup.is_file():
                atomic_bytes(assets / "cover.jpg", backup.read_bytes())
            elif book.get("cover", {}).get("source", "pdf") in {"openlibrary", "google", "upload"} or not (assets / "cover.jpg").is_file():
                raise HTTPException(409, "The original PDF cover is unavailable. Rebuild the book to restore it.")
            book["cover"] = {"source": "pdf", "page": page}
        else:
            (assets / "cover.jpg").unlink(missing_ok=True)
            book["cover"] = {"source": "none"}
        (directory / "custom-cover.jpg").unlink(missing_ok=True)
        invalidate_exports(book)
        save_book(book)
        return book


@app.put("/api/books/{book_id}")
def update_book(book_id: str, update: BookUpdate):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        if update.settings:
            proposed = update.settings.model_dump()
            if any(proposed[key] != book["settings"][key] for key in EXTRACTION_SETTINGS):
                raise HTTPException(409, "Use Reprocess to apply changes to PDF extraction settings.")
            book["settings"] = proposed
        if update.metadata:
            book["metadata"] = update.metadata.model_dump()
            book["metadata_edited"] = True
        if update.chapters is not None:
            directory = book_dir(book_id)
            chapters = [chapter.model_dump(exclude_none=True) for chapter in update.chapters]
            for chapter in chapters:
                for block in chapter["blocks"]:
                    if block.get("source_end_page", block["source_page"]) > book["stats"].get("total_pages", book["stats"]["pages"]):
                        raise HTTPException(422, "A block references a page outside this PDF.")
                    if (block.get("target_page") or 0) > book["stats"].get("total_pages", book["stats"]["pages"]):
                        raise HTTPException(422, "A contents entry links to a page outside this PDF.")
                    if block["type"] == "image" and not (directory / "assets" / block["src"]).is_file():
                        raise HTTPException(422, "An image in this book no longer exists. Reprocess the source PDF.")
            book["chapters"] = chapters
            book["stats"]["chapters"] = len(chapters)
            book["stats"]["words"] = sum(len(block.get("text", "").split()) for chapter in chapters for block in chapter["blocks"])
            book["stats"]["images"] = sum(block["type"] == "image" for chapter in chapters for block in chapter["blocks"])
        book.update(exports={}, validation={"status": "not_run", "engine": "", "messages": []}, error=None)
        save_book(book)
        return book


def retry_action(book_id, operation, *args, publish=False):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        retrying.add(book_id)
    try:
        revision = delivery.automatic_revision(book) if publish else None
        result = operation(book, *args)
        if publish:
            delivery.after_export(result, revision)
            return delivery.describe(result)
        return result
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(409, "The page could not be processed. Your saved book is unchanged.")
    finally:
        with lock:
            retrying.discard(book_id)


@app.post("/api/books/{book_id}/line-review")
def review_lines(book_id: str, request: line_review.LineReviewRequest):
    return retry_action(book_id, line_review.review, request)


@app.post("/api/books/{book_id}/preview-changes")
async def preview_changes(book_id: str, request: change_preview.Preview):
    result = await run_in_threadpool(retry_action, book_id, change_preview.preview, request)
    if result["token"]:
        # Also discard abandoned comparisons if the tab never receives the reply.
        asyncio.get_running_loop().call_later(change_preview.LIFETIME, pool.submit, change_preview.expire,
                                              book_dir(book_id), result["token"])
    return result


@app.post("/api/books/{book_id}/preview-changes/{token}")
def apply_changes(book_id: str, token: str, request: change_preview.Choices):
    return retry_action(book_id, change_preview.finish, token, request, publish=True)


@app.delete("/api/books/{book_id}/preview-changes/{token}", status_code=204)
def cancel_changes(book_id: str, token: str):
    retry_action(book_id, change_preview.finish, token)
    return Response(status_code=204)


@app.post("/api/books/{book_id}/page-retry")
def preview_retry(book_id: str, request: PageRetry):
    def prepare(book):
        if request.updated_at != book["updated_at"]:
            raise ValueError("This book has changed. Reopen it before trying again.")
        return page_retry.preview(book, request)
    return retry_action(book_id, prepare)


@app.post("/api/books/{book_id}/page-retry/{token}")
def apply_retry(book_id: str, token: str, confirm_boundaries: bool = False):
    return retry_action(book_id, page_retry.finish, token, True, confirm_boundaries, publish=True)


@app.delete("/api/books/{book_id}/page-retry/{token}", status_code=204)
def cancel_retry(book_id: str, token: str):
    retry_action(book_id, page_retry.finish, token, False)
    return Response(status_code=204)


@app.post("/api/books/{book_id}/reprocess", status_code=202)
def reprocess(book_id: str, request: Reprocess):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        if book.get("batch_status") in {"failed", "cancelled"} and not book["chapters"]:
            book.update(batch_status="pending", settings=request.settings.model_dump())
            return enqueue(book, "extract", "auto-export")
        book["rebuild_from"] = {key: book[key] for key in ("settings", "exports", "validation", "updated_at")}
        book["settings"] = request.settings.model_dump()
        book.update(exports={}, validation={"status": "not_run", "engine": "", "messages": []})
        queued = enqueue(book, "extract", "auto-export")
        queued.pop("rebuild_from", None)
        return queued


@app.post("/api/books/{book_id}/undo-rebuild")
def undo_rebuild(book_id: str):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        try:
            return editions.restore(book)
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        except (OSError, KeyError, TypeError):
            raise HTTPException(409, "The previous edition is unavailable. Your current book has been kept.")


size_readers = threading.BoundedSemaphore(2)


@app.get("/api/books/{book_id}/export-sizes")
def export_sizes(book_id: str, updated_at: Optional[str] = None):
    from backend import export_sizes as sizing

    with lock:
        book = get_book(book_id)
        require_idle(book)
        version = book["updated_at"]
        if updated_at is not None and version != updated_at:
            raise HTTPException(409, "This book changed. Reopen it to check the latest sizes.")
        if not book.get("chapters"):
            raise HTTPException(400, "Process a PDF before estimating file sizes.")
    if not size_readers.acquire(blocking=False):
        raise HTTPException(503, "Size estimates are busy. You can still export.")
    try:
        sizes = sizing.report(book, book_dir(book_id))
    except (ValueError, OSError):
        raise HTTPException(409, "Sizes are unavailable. Check that all book images are still present.")
    finally:
        size_readers.release()
    # A reader may start exporting or editing while the estimate is running.
    # Do not block that work or attach the estimate to another edition.
    with lock:
        latest = get_book(book_id)
        require_idle(latest)
        if latest["updated_at"] != version:
            raise HTTPException(409, "This book changed. Reopen it to check the latest sizes.")
    return sizes


@app.post("/api/books/{book_id}/export", status_code=202)
def export(book_id: str, request: ExportRequest):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        if not book.get("chapters"):
            raise HTTPException(400, "Process a PDF before exporting.")
        if request.format in {"both", "kepub"} and not tool_path("kepubify"):
            raise HTTPException(503, "Install kepubify using scripts/bootstrap_tools.py to enable KEPUB export.")
        if request.quality is not None:
            book["settings"]["export_quality"] = request.quality
        book["exports"] = {}
        return enqueue(book, "export", request.format)


@app.delete("/api/books/{book_id}", status_code=204)
def delete(book_id: str):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        require_no_metadata_scan(book_id)
        shutil.rmtree(book_dir(book_id))
        delivery.reports.pop(book_id, None)
    return Response(status_code=204)


@app.get("/api/books/{book_id}/assets/{filename}")
def asset(book_id: str, filename: str):
    get_book(book_id)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:jpg|jpeg|png)", filename):
        raise HTTPException(404, "Image not found.")
    path = book_dir(book_id) / "assets" / filename
    if not path.is_file():
        raise HTTPException(404, "Image not found.")
    return FileResponse(path)


@app.get("/api/books/{book_id}/source")
def source(book_id: str):
    book = get_book(book_id)
    return FileResponse(book_dir(book_id) / "source.pdf", media_type="application/pdf", filename=book["filename"], content_disposition_type="inline")


@app.get("/api/books/{book_id}/notebook")
def get_notebook(book_id: str, updated_at: Optional[str] = None):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        if updated_at is not None and updated_at != book["updated_at"]:
            raise HTTPException(409, "The book changed in another window. Reopen it to see your notes.")
        return notebook.view(book, notebook.read(book))


def _change_notebook(book_id, request, entry_id=None):
    with lock:
        book = get_book(book_id)
        require_idle(book)
        return notebook.change(book, request, entry_id)


@app.post("/api/books/{book_id}/notebook")
def add_mark(book_id: str, request: notebook.Mark):
    return _change_notebook(book_id, request)


@app.put("/api/books/{book_id}/notebook/{entry_id}")
def edit_note(book_id: str, entry_id: str, request: notebook.Note):
    return _change_notebook(book_id, request, entry_id)


@app.delete("/api/books/{book_id}/notebook/{entry_id}")
def remove_mark(book_id: str, entry_id: str, request: notebook.Version):
    return _change_notebook(book_id, request, entry_id)


notebook_writer = threading.BoundedSemaphore(1)


@app.post("/api/books/{book_id}/notebook/download/{format}")
def download_notes(book_id: str, format: str, request: notebook.Version):
    from backend.notebook_export import export_bytes

    if format not in ("epub", "kepub"):
        raise HTTPException(422, "Choose EPUB or KEPUB.")
    # Only the snapshot needs the project lock. Validation can take seconds.
    with lock:
        book = get_book(book_id)
        require_idle(book)
        entries = notebook.read(book, request)["entries"]
        if not entries:
            raise HTTPException(409, "Add an entry before exporting your notebook.")
    if not notebook_writer.acquire(blocking=False):
        raise HTTPException(409, "Another notebook is being prepared. Try again shortly.")
    try:
        data = export_bytes(book, entries, format)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(422, "Could not produce a checked notebook. Your notes are still saved.") from exc
    finally:
        notebook_writer.release()
    suffix = ".kepub.epub" if format == "kepub" else ".epub"
    return Response(data, media_type="application/epub+zip",
                    headers={"Content-Disposition": f'attachment; filename="reading-notes{suffix}"'})


@app.post("/api/books/{book_id}/screen")
def file_screen(book_id: str, request: screens.Screen):
    return retry_action(book_id, screens.preview, request)


@app.get("/api/books/{book_id}/download/{format}")
def download(book_id: str, format: str):
    book = get_book(book_id)
    if format not in {"epub", "kepub"} or format not in book.get("exports", {}):
        raise HTTPException(404, "Export this format before downloading it.")
    suffix = ".kepub.epub" if format == "kepub" else ".epub"
    title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", book["metadata"]["title"]).strip(" .")[:150] or "book"
    path = book_dir(book_id) / "exports" / ("book" + suffix)
    if not path.is_file():
        raise HTTPException(404, "Export file is missing. Export this book again.")
    return FileResponse(path, media_type="application/epub+zip", filename=title + suffix)


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=str(dist), html=True), name="frontend")
else:
    @app.get("/")
    def frontend_not_built():
        return {"message": "Iqra API is running. Build the frontend with npm --prefix frontend run build, then restart, or use the Vite dev server on port 5173."}
