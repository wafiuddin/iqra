"""Keep the selected folder separate from projects, backups and notebook files."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import errno
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import pytest

from backend import ebook_folder as folder, storage


@pytest.fixture
def edition(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "BOOKS", tmp_path / "data" / "books")
    monkeypatch.setenv("HOME", str(tmp_path))
    destination = tmp_path / "My ebooks"
    destination.mkdir()
    book = dict(id=uuid4().hex, status="ready", validation={"status": "passed"},
                exports={"epub": "download", "kepub": "download"},
                metadata={"title": "بستان الغيوم"})
    exports = storage.book_dir(book["id"]) / "exports"
    exports.mkdir(parents=True)
    (exports / "book.epub").write_bytes(b"E" * 300_000)
    (exports / "book.kepub.epub").write_bytes(b"K" * 300_000)
    (exports.parent / "source.pdf").write_bytes(b"private source")
    (exports / "notebook.epub").write_bytes(b"private notes")
    storage.save_book(book)
    return book, destination, exports


def connect(path="~/My ebooks", **options):
    return folder.configure(folder.Preferences(path=path, **options))


def test_initial_state_copy_and_disconnect(edition):
    book, destination, exports = edition
    original = deepcopy(book)
    assert not folder.settings()["path"] and folder.auto_revision() is None
    assert folder.copy_book(book, automatic=True) is None
    with pytest.raises(ValueError, match="Choose"):
        folder.copy_book(book)
    saved = connect(revision="")
    assert saved == folder.settings()
    assert saved["path"] == str(destination.resolve())
    assert saved["auto"] and saved["format"] == "both" and saved["available"]
    revision = folder.auto_revision()
    assert revision == saved["revision"] and revision
    result = folder.copy_book(book, automatic=True, revision=revision)
    assert result == folder.copy_book(book)
    assert result["files"] == {"epub": "بستان الغيوم.epub", "kepub": "بستان الغيوم.kepub.epub"}
    assert set(destination.iterdir()) == {destination / name for name in result["files"].values()}
    for suffix in (".epub", ".kepub.epub"):
        assert (destination / ("بستان الغيوم" + suffix)).read_bytes() == (exports / ("book" + suffix)).read_bytes()
    assert storage.read_book(book["id"]) == book == original
    disconnected = connect("", revision=revision)
    assert disconnected["revision"] != revision and not disconnected["available"]
    assert folder.auto_revision() is None
    assert len(list(destination.iterdir())) == 2


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_only_current_selected_format_and_explicit_samples(edition, fmt):
    book, destination, _ = edition
    connect(auto=False, format=fmt)
    assert folder.auto_revision() is None
    assert folder.copy_book(book, automatic=True) is None
    connect(format=fmt)
    book["sample"] = "moon"
    assert folder.copy_book(book, automatic=True) is None
    assert not list(destination.iterdir())
    assert list(folder.copy_book(book)["files"]) == [fmt]
    del book["exports"][fmt]
    with pytest.raises(ValueError, match="Export"):
        folder.copy_book(book)
    assert len(list(destination.iterdir())) == 1


@pytest.mark.parametrize("changes", [dict(status="exporting"), dict(exports={}), dict(batch_status="pending"),
                                     dict(validation={"status": "failed"}), dict(error="stale edition")])
def test_skip_unverified_editions(edition, changes):
    book, destination, _ = edition
    connect()
    book.update(changes)
    assert folder.copy_book(book, automatic=True) is None
    with pytest.raises(ValueError, match="Export"):
        folder.copy_book(book)
    assert not list(destination.iterdir())


def test_configuration_errors_leave_existing_setting_alone(edition, tmp_path):
    _, destination, exports = edition
    saved = connect()
    alias = tmp_path / "alias"
    alias.symlink_to(destination, target_is_directory=True)
    for path in ("../relative", "~someone", tmp_path / "missing", exports, storage.BOOKS.parent,
                 exports / "book.epub", alias):
        with pytest.raises(ValueError):
            connect(str(path))
        assert folder.settings() == saved
    assert not (tmp_path / "missing").exists()


def test_replaced_volume_and_symbolic_links_require_new_consent(edition, tmp_path, monkeypatch):
    book, dest, _ = edition
    revision = connect()["revision"]
    original = dest.rename(tmp_path / "original")
    with monkeypatch.context() as patch:
        patch.setattr(folder, "_directory", lambda *args: pytest.fail("drive touched during enqueue"))
        assert folder.auto_revision() == revision
    for action in ("missing", "replaced", "link"):
        if action == "replaced":
            dest.mkdir()
        elif action == "link":
            dest.rmdir()
            dest.symlink_to(original, target_is_directory=True)
        assert not folder.settings()["available"]
        with pytest.raises(ValueError):
            folder.copy_book(book, automatic=True, revision=revision)
        if action == "missing":
            assert not dest.exists()
    assert not list(original.iterdir())


def test_stale_requests_and_a_setting_change_mid_copy(edition, tmp_path, monkeypatch):
    book, dest, _ = edition
    other = tmp_path / "other"
    other.mkdir()
    old = connect()["revision"]
    with pytest.raises(ValueError, match="changed"):
        connect(str(other), revision="")
    original_copy = folder.shutil.copyfileobj

    def switch(*args, **kwargs):
        original_copy(*args, **kwargs)
        connect(str(other), revision=old)

    monkeypatch.setattr(folder.shutil, "copyfileobj", switch)
    with pytest.raises(ValueError, match="changed"):
        folder.copy_book(book, automatic=True, revision=old)
    with pytest.raises(ValueError, match="changed"):
        folder.copy_book(book, revision=old)
    assert not list(dest.iterdir()) and not list(other.iterdir())


def test_drive_replaced_during_copy_does_not_publish(edition, tmp_path, monkeypatch):
    book, dest, _ = edition
    connect()
    original_copy = folder.shutil.copyfileobj
    unplugged = tmp_path / "unplugged"

    def switch(*args, **kwargs):
        original_copy(*args, **kwargs)
        dest.rename(unplugged)
        dest.mkdir()

    monkeypatch.setattr(folder.shutil, "copyfileobj", switch)
    with pytest.raises(ValueError, match="Reconnect"):
        folder.copy_book(book)
    assert not list(dest.iterdir()) and not list(unplugged.iterdir())


def test_incomplete_or_redirected_exports_are_not_published(edition):
    book, dest, exports = edition
    connect()
    (exports / "book.kepub.epub").unlink()
    with pytest.raises(ValueError):
        folder.copy_book(book)
    alias = exports.rename(exports.parent / "elsewhere")
    (alias / "book.kepub.epub").write_bytes(b"elsewhere")
    exports.symlink_to(alias, target_is_directory=True)
    with pytest.raises(ValueError):
        folder.copy_book(book)
    assert not list(dest.iterdir())


def test_file_arriving_between_check_and_publication_is_preserved(edition, monkeypatch):
    book, dest, _ = edition
    book["metadata"]["title"] = "Postcard"
    connect(format="epub")
    original_link = os.link

    def collision(temp, name, **kwargs):
        if name == "Postcard.epub":
            (dest / name).write_bytes(b"earlier")
        return original_link(temp, name, **kwargs)

    monkeypatch.setattr(os, "link", collision)
    assert folder.copy_book(book) == {"files": {"epub": "Postcard (2).epub"}}
    assert (dest / "Postcard.epub").read_bytes() == b"earlier"
    assert len(list(dest.iterdir())) == 2


def test_copy_never_follows_export_or_destination_symlinks(edition, tmp_path):
    book, destination, exports = edition
    connect(format="epub")
    book["metadata"]["title"] = "The tide"
    private = tmp_path / "private"
    private.write_bytes(b"secret")
    (destination / "The tide.epub").symlink_to(private)
    saved = folder.copy_book(book)
    assert saved == {"files": {"epub": "The tide (2).epub"}}
    assert private.read_bytes() == b"secret"
    (exports / "book.epub").unlink()
    (exports / "book.epub").symlink_to(private)
    with pytest.raises(ValueError):
        folder.copy_book(book)
    assert len(list(destination.iterdir())) == 2


@pytest.mark.parametrize("fat", [False, True])
def test_changed_editions_and_concurrent_saves_leave_earlier_copies_intact(edition, fat, monkeypatch):
    book, destination, exports = edition
    connect(format="epub")
    if fat:
        def no_links(*args, **kwargs):
            raise OSError(errno.ENOTSUP, "No hard links")

        monkeypatch.setattr(os, "link", no_links)
    book["metadata"]["title"] = "../Sea:/Cave?.KEPUB.EPUB"
    (destination / "SeaCave.epub").write_bytes(b"keep")
    first = folder.copy_book(book)
    assert first == {"files": {"epub": "SeaCave (2).epub"}}
    (exports / "book.epub").write_bytes(b"E" * 299_999 + b"!")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(folder.copy_book, [book, book]))
    assert results == [{"files": {"epub": "SeaCave (3).epub"}}] * 2
    assert (destination / "SeaCave.epub").read_bytes() == b"keep"
    assert (destination / "SeaCave (2).epub").read_bytes() == b"E" * 300_000
    assert (destination / "SeaCave (3).epub").read_bytes() == b"E" * 299_999 + b"!"
    assert len(list(destination.iterdir())) == 3


def test_long_titles_and_safe_fallback(edition):
    book, _, _ = edition
    connect(format="kepub")
    for title in ("بستان" * 90, "🌱" * 450, "NUL", "...", ".\u202e/.."):
        book["metadata"]["title"] = title
        name = folder.copy_book(book)["files"]["kepub"]
        assert len(name.encode()) < 255
        assert name.endswith(".kepub.epub") and not name.startswith((".", "NUL.", "/"))


def test_write_error_removes_partial_and_keeps_the_source(edition, monkeypatch):
    book, destination, exports = edition
    connect()

    def fail(src, output, **kwargs):
        output.write(b"partial")
        raise OSError("do not display private path")

    monkeypatch.setattr(folder.shutil, "copyfileobj", fail)
    with pytest.raises(ValueError) as error:
        folder.copy_book(book)
    assert "private path" not in str(error.value)
    assert not list(destination.iterdir())
    assert (exports / "book.epub").stat().st_size == 300_000


def test_chooser_is_optional_and_never_applies_a_selection(edition, monkeypatch):
    saved = connect()
    monkeypatch.setattr(folder.sys, "platform", "darwin")
    monkeypatch.setattr(folder, "_chooser", str(Path(__file__).resolve()))
    prompt = iter(["/Users/reader/My Books/\n", "\n", "timeout"])

    def pick(command, **options):
        assert command[1] == "-e" and "choose folder" in command[2]
        assert options["timeout"] and not options.get("shell")
        result = next(prompt)
        if result == "timeout":
            raise subprocess.TimeoutExpired(command, 120)
        return subprocess.CompletedProcess(command, 0, stdout=result)

    monkeypatch.setattr(folder.subprocess, "run", pick)
    assert folder.choose() == {"path": "/Users/reader/My Books/"}
    assert folder.choose() == {"path": None}
    with pytest.raises(ValueError, match="path"):
        folder.choose()
    monkeypatch.setattr(folder.sys, "platform", "linux")
    with pytest.raises(ValueError, match="path"):
        folder.choose()
    assert folder.settings()["path"] == saved["path"]
