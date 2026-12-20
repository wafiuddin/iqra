"""Plan image references from source bytes and check the exact bytes shipped."""
from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from contextvars import ContextVar

from .image_quality import optimized_image


def _digest(stream):
    checksum = hashlib.sha256()
    for chunk in iter(lambda: stream.read(256 * 1024), b""):
        checksum.update(chunk)
    return checksum.digest()


def image_quality(book, name, quality):
    # Keep the selected cover, the map that doubles as a cover, and the
    # original table / spread pixels. Compact can trim a PDF-generated cover.
    if name == "cover.jpg":
        if book.get("cover", {}).get("source") != "pdf" or quality != "compact":
            return "original"
    if name == f"page-{book['settings'].get('cover_page')}.jpg" or name.startswith("table-"):
        return "original"
    return quality


class ImageCatalog:
    """Choose the first identical illustration in spine order, independently per pass."""

    def __init__(self, book, directory):
        self.book = book
        self.assets = directory / "assets"
        self._names = {}
        self._by_size = {}

    def resolve(self, name):
        if name not in self._names:
            if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:jpg|jpeg|png)", name):
                raise ValueError("Invalid image reference in book content.")
            source = self.assets / name
            if not source.is_file():
                raise ValueError(f"Missing book image: {name}. Reprocess the source PDF.")
            # File preview locates a spread by its two physical side names.
            # Even a blank half needs an independent address on every page.
            if re.fullmatch(r"page-[0-9]+-(left|right)\.png", name):
                self._names[name] = name
                return name
            # Only read candidates of the same size. A cover and any
            # interior occurrence of it have independent publication roles.
            key = (source.suffix, name == "cover.jpg", image_quality(self.book, name, "balanced"),
                   source.stat().st_size)
            if key not in self._by_size:
                self._by_size[key] = name
                self._names[name] = name
            else:
                matches = self._by_size[key]
                if isinstance(matches, str):
                    with (self.assets / matches).open("rb") as previous:
                        self._by_size[key] = matches = {_digest(previous): matches}
                with source.open("rb") as stream:
                    self._names[name] = matches.setdefault(_digest(stream), name)
        return self._names[name]


# A pair can contain thousands of images. Keep only short digests until the
# two independent archive reads finish. No data is shared between projects.
_approved = ContextVar("approved_image_bytes", default=None)


@contextmanager
def verification_session():
    token = _approved.set({})
    try:
        yield
    finally:
        _approved.reset(token)


def payload(path, quality):
    data = optimized_image(path, quality)
    cache = _approved.get()
    if cache is not None and data is not None:
        with path.open("rb") as source:
            cache[(quality, _digest(source))] = hashlib.sha256(data).digest()
    return data


def matches(archive, path, quality):
    with archive.open("EPUB/images/" + path.name) as saved, path.open("rb") as source:
        received = _digest(saved)
        original = _digest(source)
    if received == original:
        return True
    # A separate verification run has no cached approvals. Reproduce the
    # selected encoding from the source, never from an archive declaration.
    expected = (_approved.get() or {}).get((quality, original))
    if expected is None:
        data = optimized_image(path, quality)
        if data is None:
            return False
        expected = hashlib.sha256(data).digest()
    return received == expected
