"""Opt-in portable Iqra books. Treat a restore as a new, untrusted import."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Literal, Optional

from PIL import Image
from pydantic import Field, model_serializer

from backend import spreads, storage, worker
from backend.models import BookUpdate, StrictModel

MAX_ARCHIVE = 512 * 1024 * 1024
_MAX_MEMBERS = 12000
_MAX_PDF = 100 * 1024 * 1024
_MAX_PART = 32 * 1024 * 1024
_IMAGE = re.compile(r"[a-zA-Z0-9_-]{1,128}\.(?:jpg|jpeg|png)")
_INVALID = "Choose a complete, unmodified Iqra backup."
_TOO_LARGE = "A portable book can be up to 512 MB."


def cleanup():
    """Run under the server lock, before any portable jobs are accepted."""
    for path in storage.BOOKS.parent.glob(".portable-*"):
        if path.is_symlink() or not re.fullmatch(r"\.portable-[a-z0-9_]{8}(?:\.zip)?", path.name):
            continue
        if path.suffix == ".zip" and path.is_file():
            path.unlink(missing_ok=True)
        elif not path.suffix and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)


class _Manifest(StrictModel):
    format: Literal["iqra"]
    version: Literal[1]
    filename: str = Field(max_length=250)
    previous: bool


class _Warning(StrictModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    severity: Literal["warning", "info"]
    message: str = Field(max_length=2000)
    pages: list[int] = Field(max_length=1500)


class _Detection(StrictModel):
    value: str = Field(max_length=500)
    source: Literal["pdf_metadata", "page_text", "ocr", "filename", "none"]
    confidence: Literal["high", "medium", "low"]
    page: Optional[int] = Field(default=None, ge=1, le=1500)
    evidence: Optional[str] = Field(default=None, max_length=500)
    role: Optional[Literal["editor", "compiler"]] = None
    ambiguous_name: Optional[Literal[True]] = None

    @model_serializer(mode="wrap")
    def _optional_evidence(self, serialize):
        # Older readers of version 1 reject unknown keys, even when null.
        data = serialize(self)
        if self.ambiguous_name is None:
            data.pop("ambiguous_name", None)
        return data


class _Suggestions(StrictModel):
    title: _Detection
    author: _Detection


class _Edition(StrictModel):
    contents: BookUpdate
    metadata_edited: bool
    metadata_detection: Optional[_Suggestions] = None
    source_spans: bool
    page_progression: Optional[Literal["ltr", "rtl"]] = None
    custom_cover: bool
    pdf_cover: bool
    warnings: list[_Warning] = Field(max_length=5000)


def _snapshot(book, directory):
    if book.get("status") != "ready" or not book.get("chapters") or directory.is_symlink():
        raise ValueError("Wait for this book to finish converting before backing it up.")
    suggestions = book.get("metadata_detection") or {}
    return _Edition(
        contents={k: book[k] for k in ("metadata", "settings", "chapters")},
        metadata_edited=bool(book.get("metadata_edited")),
        metadata_detection=({k: suggestions[k] for k in ("title", "author")}
                            if "title" in suggestions and "author" in suggestions else None),
        source_spans=bool(book.get("source_spans")), page_progression=book.get("page_progression"),
        custom_cover=book.get("cover", {}).get("source") in {"upload", "openlibrary", "google"},
        pdf_cover=(directory / "assets" / "pdf-cover.jpg").is_file(), warnings=book.get("warnings", []),
    )


def _project(edition, total, book_id, filename):
    """Derive all paths, IDs, statistics and operational state here."""
    content = edition.contents
    if not content.chapters or not content.metadata or not content.settings:
        raise ValueError(_INVALID)
    settings = content.settings
    first, last = settings.start_page, settings.end_page or total
    if not 1 <= first <= last <= total or (settings.cover_page or 0) > total:
        raise ValueError(_INVALID)
    blocks = [b for ch in content.chapters for b in ch.blocks]
    if (any(not first <= ch.source_page <= last for ch in content.chapters)
            or any(not first <= b.source_page <= (b.source_end_page or b.source_page) <= last
                   or (b.target_page or 0) > total or (b.src and not _IMAGE.fullmatch(b.src)) for b in blocks)
            or any(not 1 <= page <= total for w in edition.warnings for page in w.pages)):
        raise ValueError(_INVALID)
    assets = {f"source-{n}.jpg" for n in range(first, last + 1)}
    assets.update(b.src for b in blocks if b.src)
    if edition.pdf_cover:
        assets.add("pdf-cover.jpg")
    if edition.custom_cover or settings.cover_page:
        assets.add("cover.jpg")
    cover = (dict(source="upload", filename="cover.jpg") if edition.custom_cover else
             dict(source="pdf", page=settings.cover_page) if settings.cover_page else dict(source="none"))
    counts = {w.code: len(set(w.pages)) for w in edition.warnings}
    book = dict(id=book_id, filename=filename, created_at=storage.now(), updated_at=storage.now(),
                extraction_revision=uuid.uuid4().hex, metadata_edited=edition.metadata_edited,
                metadata=content.metadata.model_dump(), settings=settings.model_dump(), cover=cover,
                source_spans=edition.source_spans, page_progression=edition.page_progression,
                warnings=[w.model_dump() for w in edition.warnings],
                chapters=[ch.model_dump(exclude_none=True) for ch in content.chapters])
    if edition.metadata_detection:
        book["metadata_detection"] = edition.metadata_detection.model_dump(exclude_none=True)
    book["stats"] = dict(pages=last-first+1, total_pages=total, chapters=len(content.chapters),
                         images=sum(b.type == "image" for b in blocks),
                         preserved_pages=len({b.source_page for b in blocks if spreads.is_sheet(b.model_dump())}),
                         ocr_pages=counts.get("ocr_review", 0), blank_pages=counts.get("blank_pages_omitted", 0),
                         words=sum(len(b.text.split()) for b in blocks))
    return book, assets


def _write(archive, name, item):
    if isinstance(item, Path):
        if item.is_symlink() or not item.is_file():
            raise ValueError(_INVALID)
        size = item.stat().st_size
    else:
        item = item.model_dump_json().encode()
        size = len(item)
    if size > (_MAX_PDF if name == "source.pdf" else _MAX_PART):
        raise ValueError("A file in this book is too large to back up.")
    if len(archive.filelist) >= _MAX_MEMBERS or archive.fp.tell() + size > MAX_ARCHIVE:
        raise ValueError(_TOO_LARGE)
    if isinstance(item, Path):
        archive.write(item, name)
    else:
        archive.writestr(name, item)


def backup(book) -> Path:
    """Return a private temporary file. The response owner must unlink it."""
    directory = storage.book_dir(book["id"])
    previous = book.get("previous_edition", {}).get("extraction_revision")
    with tempfile.NamedTemporaryFile(dir=storage.BOOKS.parent, prefix=".portable-", suffix=".zip",
                                     delete=False) as output:
        path = Path(output.name)
    try:
        if directory.is_symlink() or book.get("status") != "ready" or not book.get("chapters"):
            raise ValueError("Wait for this book to finish converting before backing it up.")
        manifest = _Manifest(format="iqra", version=1, filename=book["filename"], previous=bool(previous))
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            _write(archive, "manifest.json", manifest)
            _write(archive, "source.pdf", directory / "source.pdf")
            versions = [("current", directory, book)]
            if previous:
                if not re.fullmatch(r"[a-f0-9]{32}|legacy", previous):
                    raise ValueError(_INVALID)
                prior = directory / (".edition-" + previous)
                if prior.is_symlink() or (prior / "book.json").is_symlink():
                    raise ValueError(_INVALID)
                undo = json.loads((prior / "book.json").read_text(encoding="utf-8"))
                if undo["id"] != book["id"] or (undo.get("extraction_revision") or "legacy") != previous:
                    raise ValueError(_INVALID)
                versions.append(("previous", prior, undo))
            for key, source, state in versions:
                if source.is_symlink() or (source / "assets").is_symlink():
                    raise ValueError(_INVALID)
                edition = _snapshot(state, source)
                _, names = _project(edition, state["stats"]["total_pages"], state["id"], state["filename"])
                _write(archive, key + "/edition.json", edition)
                for name in sorted(names):
                    _write(archive, key + "/assets/" + name, source / "assets" / name)
        if path.stat().st_size > MAX_ARCHIVE:
            raise ValueError(_TOO_LARGE)
        return path
    except Exception as exc:
        path.unlink(missing_ok=True)
        if type(exc) is ValueError:
            raise
        raise ValueError("The book could not be backed up. Check its saved files and free space.") from exc


def _check_size(stream):
    # Our writer emits a single standard directory with no archive comment.
    # Bound its allocation before handing an uploaded file to ZipFile.
    size = stream.seek(0, os.SEEK_END)
    if size > MAX_ARCHIVE:
        raise ValueError(_TOO_LARGE)
    if size < 22:
        raise ValueError(_INVALID)
    stream.seek(-22, os.SEEK_END)
    signature, disk, start, count, total, length, offset, comment = struct.unpack("<4s4H2IH", stream.read(22))
    if (signature != b"PK\x05\x06" or disk or start or comment or count != total or total > _MAX_MEMBERS
            or length > _MAX_MEMBERS * 320 or offset + length != size - 22):
        raise ValueError(_INVALID)


def _members(archive):
    seen = set()
    size = 0
    for entry in archive.infolist():
        name = entry.filename
        size += entry.file_size
        if (name != entry.orig_filename or name.casefold() in seen or entry.flag_bits & 1
                or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                or entry.compress_type != zipfile.ZIP_STORED or entry.file_size != entry.compress_size
                or entry.file_size > (_MAX_PDF if name == "source.pdf" else _MAX_PART)
                or (name == "manifest.json" and entry.file_size > 4096)
                or size > MAX_ARCHIVE or len(seen) >= _MAX_MEMBERS):
            raise ValueError(_INVALID)
        seen.add(name.casefold())


def _unpack(stream, project):
    _check_size(stream)
    # Starlette uploads use SpooledTemporaryFile. Python 3.9 supports seek()
    # on that object but omits seekable(), which ZipFile.open requires.
    if not hasattr(stream, "seekable"):
        from types import SimpleNamespace
        stream = SimpleNamespace(read=stream.read, seek=stream.seek, tell=stream.tell, seekable=lambda: True)
    with zipfile.ZipFile(stream) as archive:
        _members(archive)
        manifest = _Manifest.model_validate_json(archive.read("manifest.json"), strict=True)
        if re.search(r"[/\\\x00-\x1f]", manifest.filename):
            raise ValueError(_INVALID)
        expected = {"manifest.json", "source.pdf"}
        pdf = project / "source.pdf"
        with archive.open("source.pdf") as src, pdf.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        # Keep MuPDF access isolated from FastAPI's threads, as in conversion.
        check = subprocess.run([sys.executable, "-m", "backend.portable", str(pdf)], cwd=storage.ROOT,
                               capture_output=True, check=True, text=True, timeout=45)
        total = int(check.stdout.strip())
        book_id = uuid.uuid4().hex
        versions = []
        for key in (["current", "previous"] if manifest.previous else ["current"]):
            name = key + "/edition.json"
            expected.add(name)
            edition = _Edition.model_validate_json(archive.read(name), strict=True)
            book, names = _project(edition, total, book_id, manifest.filename)
            folder = project if key == "current" else project / (".edition-" + book["extraction_revision"])
            assets = folder / "assets"
            assets.mkdir(parents=True)
            # No archive member path is used as a destination. Take only
            # validated leaf names from this edition's required asset list.
            for leaf in sorted(names):
                member = key + "/assets/" + leaf
                expected.add(member)
                path = assets / leaf
                with archive.open(member) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                with Image.open(path, formats=["PNG" if leaf.endswith(".png") else "JPEG"]) as image:
                    if image.width * image.height > 20_000_000 or getattr(image, "n_frames", 1) != 1:
                        raise ValueError(_INVALID)
                    image.load()
            if edition.custom_cover:
                shutil.copyfile(assets / "cover.jpg", folder / "custom-cover.jpg")
            versions.append((book, folder))
        if set(archive.namelist()) != expected:
            raise ValueError(_INVALID)
    return versions


def restore(stream) -> dict:
    """Build fresh downloads and publish the new project only after success."""
    try:
        with tempfile.TemporaryDirectory(prefix=".portable-", dir=storage.BOOKS.parent) as workspace:
            project = Path(workspace) / "project"
            project.mkdir()
            versions = _unpack(stream, project)
            book, _ = versions[0]
            for state, folder in reversed(versions):
                worker.prepare_exports(state, folder, "both" if storage.tool_path("kepubify") else "epub")
                if state is not book:
                    book["previous_edition"] = dict(extraction_revision=state["extraction_revision"],
                                                    saved_at=state["updated_at"], title=state["metadata"]["title"],
                                                    pages=state["stats"]["pages"], chapters=len(state["chapters"]))
                storage.atomic_json(folder / "book.json", state)
            destination = storage.book_dir(book["id"])
            destination.mkdir()  # Reserve a new name. Reject even an empty existing project.
            try:
                project.rename(destination)
            except OSError:
                destination.rmdir()
                raise
            return book
    except Exception as exc:
        if type(exc) is ValueError and str(exc) == _TOO_LARGE:
            raise
        raise ValueError("The backup could not be restored. Check the archive and free space. Existing books are unchanged.") from exc


if __name__ == "__main__":
    import pymupdf

    with pymupdf.open(sys.argv[1]) as pdf:
        if (not pdf.is_pdf or pdf.needs_pass or pdf.is_encrypted
                or (pdf.metadata or {}).get("encryption") or not 1 <= len(pdf) <= 1500):
            raise ValueError(_INVALID)
        print(len(pdf))
