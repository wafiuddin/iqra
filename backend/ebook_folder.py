"""Optional local copies of completed ebooks, separate from editable projects."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import errno
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import threading
from typing import Literal, Optional
import unicodedata
from uuid import uuid4

from pydantic import Field, StrictBool

from backend import collection, storage
from backend.models import StrictModel


class Preferences(StrictModel):
    path: str = Field(default="", max_length=4096)
    auto: StrictBool = True
    format: Literal["both", "epub", "kepub"] = "both"
    revision: Optional[str] = Field(default=None, max_length=128)


class _Location(Preferences):
    revision: str = ""
    device: int = -1
    inode: int = -1


_settings_lock = threading.Lock()
_choosing = threading.Lock()
_writers = threading.Condition()
_writing = set()
_unavailable = "Reconnect the drive or choose a writable ebook folder in Settings."
_stale = "The ebook folder settings changed. Check the new location before saving."
_suffix = {"epub": ".epub", "kepub": ".kepub.epub"}
_chooser = "/usr/bin/osascript"


def _config():
    return storage.BOOKS.parent / "ebook-folder.json"


def _read():
    try:
        return _Location.model_validate_json(_config().read_bytes(), strict=True)
    except FileNotFoundError:
        return _Location()
    except (OSError, ValueError):
        raise ValueError("Could not read your ebook folder settings.") from None


def auto_revision() -> Optional[str]:
    """Capture consent at the start of a job without probing an external drive."""
    prefs = _read()
    return prefs.revision if prefs.path and prefs.auto else None


def _check_revision(revision):
    if revision is not None and revision != _read().revision:
        raise ValueError(_stale)


def _check_target(prefs, info):
    if (info.st_dev, info.st_ino) != (prefs.device, prefs.inode):
        raise ValueError(_unavailable)


@contextmanager
def _directory(path, saved=None):
    # Use this handle for every destination operation, even if an external
    # volume disappears or another directory is later mounted at this path.
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if saved:
            _check_target(saved, info)
        if not os.access(".", os.W_OK | os.X_OK, dir_fd=fd):
            raise ValueError(_unavailable)
        yield fd, info
    finally:
        os.close(fd)


def _public(prefs, available):
    return dict(prefs.model_dump(exclude={"device", "inode"}), available=available,
                chooser=sys.platform == "darwin" and Path(_chooser).is_file())


def settings():
    prefs = _read()
    if prefs.path:
        try:
            with _directory(prefs.path, prefs):
                return _public(prefs, True)
        except (OSError, ValueError):
            pass
    return _public(prefs, False)


def configure(prefs: Preferences):
    saved = _Location(**prefs.model_dump(exclude={"revision"}), revision=uuid4().hex)
    if prefs.path:
        if "\0" in prefs.path or not (prefs.path.startswith(("/", "~/")) or prefs.path == "~"):
            raise ValueError("Enter an absolute folder path or start with ~/.")
        try:
            path = Path(prefs.path).expanduser()
            if path.is_symlink():
                raise ValueError("Choose the folder itself instead of a symbolic link.")
            path = path.resolve(strict=True)
            if path.is_relative_to(storage.BOOKS.parent.resolve()):
                raise ValueError("Choose a folder outside Iqra’s project data.")
            with _directory(path) as (_, info):
                saved.path = str(path)
                saved.device, saved.inode = info.st_dev, info.st_ino
        except (OSError, RuntimeError):
            raise ValueError(_unavailable) from None
    with _settings_lock:
        _check_revision(prefs.revision)
        try:
            storage.atomic_json(_config(), saved.model_dump())
        except OSError:
            raise ValueError("Could not save your ebook folder settings.") from None
    return _public(saved, bool(saved.path))


def choose():
    """Return a selection for review. The dialog alone never changes settings."""
    if sys.platform != "darwin" or not Path(_chooser).is_file():
        raise ValueError("Enter the ebook folder path on this computer.")
    if not _choosing.acquire(blocking=False):
        raise ValueError("A folder chooser is already open.")
    try:
        script = """try
            activate
            return POSIX path of (choose folder with prompt "Choose a folder for your Iqra ebooks")
        on error number -128
            return ""
        end try"""
        result = subprocess.run([_chooser, "-e", script], capture_output=True, text=True, check=True, timeout=120)
        return {"path": result.stdout.rstrip("\r\n") or None}
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise ValueError("Could not open the folder chooser. Enter the folder path instead.") from None
    finally:
        _choosing.release()


def _title(value):
    # Leave room for a numeric suffix and both extensions on removable drives.
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', '', value)
    value = unicodedata.normalize("NFC", value).encode()[:210].decode(errors="ignore").strip(" .")
    value = re.sub(r"(?i)(?:\.(?:k?epub|pdf))+$", "", value).rstrip(" .") or "Book"
    if re.match(r"(?i)^(?:con|aux|prn|nul|com[1-9]|lpt[1-9])(?:\.|$)", value):
        return "_" + value
    return value


def _same_file(fd, name, info, source):
    """Only inspect the exact candidate. Skip links, unreadable files and devices."""
    try:
        if not stat.S_ISREG(info.st_mode) or info.st_size != os.fstat(source.fileno()).st_size:
            return False
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as other:
            if not os.path.samestat(info, os.fstat(other.fileno())):
                return False
            source.seek(0)
            for chunk in iter(lambda: source.read(256 * 1024), b""):
                if other.read(len(chunk)) != chunk:
                    return False
            return not other.read(1)
    except OSError:
        return False


@contextmanager
def _one_writer(prefs, title):
    # A second copy of this title must not mistake an in-progress FAT write
    # for a different edition. Other titles and settings can still proceed.
    key = (prefs.device, prefs.inode, title.casefold())
    with _writers:
        _writers.wait_for(lambda: key not in _writing)
        _writing.add(key)
    try:
        _check_revision(prefs.revision)
        yield
    finally:
        with _writers:
            _writing.remove(key)
            _writers.notify_all()


def _new_file(fd, name, source, prefs):
    """Exclusive creation also works on FAT readers without hard links."""
    new = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    with os.fdopen(new, "wb") as stream:
        try:
            source.seek(0)
            shutil.copyfileobj(source, stream, length=256 * 1024)
            stream.flush()
            os.fsync(new)
            _check_target(prefs, os.stat(prefs.path, follow_symlinks=False))
            _check_revision(prefs.revision)
        except Exception:
            if os.path.samestat(os.fstat(new), os.stat(name, dir_fd=fd, follow_symlinks=False)):
                os.unlink(name, dir_fd=fd)
            raise


def _save_new(fd, name, source, prefs):
    # Prefer atomic publication on a normal desktop volume. A file created by
    # someone else during the copy still wins, including a symbolic link.
    temp = f".iqra-{uuid4().hex}.tmp"
    _new_file(fd, temp, source, prefs)
    try:
        with _settings_lock:
            _check_revision(prefs.revision)
            os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        return
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.ENOSYS):
            raise
    finally:
        os.unlink(temp, dir_fd=fd)
    # Release space from the staged file before trying the FAT fallback.
    _check_revision(prefs.revision)
    _new_file(fd, name, source, prefs)


def _publish(fd, title, suffix, source, prefs):
    index = 1
    while True:
        name = title + ("" if index == 1 else f" ({index})") + suffix
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            try:
                _save_new(fd, name, source, prefs)
                return name
            except FileExistsError:
                continue  # Recheck this name if it appeared during the write.
        if _same_file(fd, name, info, source):
            _check_revision(prefs.revision)
            return name
        index += 1


@contextmanager
def _sources(book_id, formats):
    # Pin the approved files before copying either format. Don't follow a
    # substituted exports folder or start a pair when one member is missing.
    with ExitStack() as stack:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        project = os.open(storage.book_dir(book_id), flags)
        stack.callback(os.close, project)
        exports = os.open("exports", flags, dir_fd=project)
        stack.callback(os.close, exports)
        sources = {}
        for fmt in formats:
            fd = os.open("book" + _suffix[fmt], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=exports)
            sources[fmt] = stack.enter_context(os.fdopen(fd, "rb"))
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not info.st_size:
                raise ValueError("Export this book again before saving.")
        yield sources


def copy_book(book, *, automatic=False, revision=None):
    """Copy only approved downloads. Never alter the project or its validation."""
    prefs = _read()
    if revision is not None and revision != prefs.revision:
        raise ValueError(_stale)
    if automatic and (not prefs.auto or not prefs.path or book.get("sample")):
        return None
    if not prefs.path:
        raise ValueError("Choose an ebook folder in Settings first.")
    formats = [fmt for fmt in _suffix if prefs.format in ("both", fmt) and collection.eligible(book, fmt)]
    if not formats:
        if automatic:
            return None
        raise ValueError("Export your selected format and check the book before saving.")
    files = {}
    try:
        title = _title(book["metadata"]["title"])
        with _one_writer(prefs, title), _directory(prefs.path, prefs) as (fd, _):
            with _sources(book["id"], formats) as sources:
                for fmt, source in sources.items():
                    _check_revision(prefs.revision)
                    files[fmt] = _publish(fd, title, _suffix[fmt], source, prefs)
        return {"files": files}
    except OSError:
        raise ValueError("Could not save the ebook. Check the folder, available space and exports.") from None
