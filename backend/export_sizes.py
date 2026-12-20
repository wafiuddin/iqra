"""Estimate both downloads using saved reading documents and a few JPEGs."""
from __future__ import annotations

import zlib
from pathlib import Path

from . import epub, export_assets, image_quality

SAMPLE_LIMIT = 5
PRESETS = ("original", "balanced", "compact")


def _images(book, images, quality):
    fixed = 0
    eligible = []
    for path, size in images:
        if (size >= image_quality.MIN_BYTES and path.suffix.lower() in {".jpg", ".jpeg"}
                and export_assets.image_quality(book, path.name, quality) != "original"):
            if path.name == "cover.jpg":
                # Only Compact can recompress a PDF cover. Keep this single,
                # often atypical illustration out of both body samples.
                data = image_quality.optimized_image(path, quality)
                fixed += len(data) if data is not None else size
            else:
                eligible.append((path, size))
        else:
            fixed += size
    if not eligible:
        return fixed
    # Size strata keep front matter or a single giant spread from being the
    # only sample. Weight each stratum by its own saved bytes.
    eligible.sort(key=lambda item: item[1])
    groups = min(SAMPLE_LIMIT, len(eligible))
    for i in range(groups):
        row = eligible[i * len(eligible) // groups:(i + 1) * len(eligible) // groups]
        path, size = row[len(row) // 2]
        data = image_quality.optimized_image(path, quality)
        ratio = len(data) / size if data is not None else 1
        fixed += round(sum(n for _, n in row) * ratio)
    return fixed


def _zip_size(name, content):
    # ASCII member names, no ZIP comment or extras. OTF and picture payloads
    # are stored, while XHTML and other strings use raw DEFLATE.
    cost = 76 + 2 * len(name.encode("utf-8"))
    if content is not None:
        encoder = zlib.compressobj(wbits=-15)
        cost += len(encoder.compress(content.encode("utf-8"))) + len(encoder.flush())
    return cost


def report(book, directory: Path):
    outputs = {"epub": "book.epub", "kepub": "book.kepub.epub"}
    current = {}
    for fmt, name in outputs.items():
        path = directory / "exports" / name
        if fmt in book.get("exports", {}) and path.is_file():
            current[fmt] = path.stat().st_size
    saved = book["settings"].get("export_quality", "original" if current else "balanced")
    # No PDF reads, temporary ebooks, validation jobs or writes. Measure
    # the same documents, subset and unique illustrations the writer uses.
    base = 22 + _zip_size("mimetype", None) + len("application/epub+zip")
    fonts = dict.fromkeys(PRESETS, 0)
    images = []
    markup = 0
    for name, value in epub.publication_files(book, directory).items():
        if isinstance(value, Path):
            base += _zip_size(name, None)
            if name.startswith("EPUB/fonts/"):
                fonts["original"] = value.stat().st_size
                fonts["balanced"] = fonts["compact"] = len(epub.font_bytes(book, value, "balanced"))
            else:
                images.append((value, value.stat().st_size))
        else:
            size = _zip_size(name, value)
            base += size
            if name.endswith(".xhtml"):
                markup += size
    # KEPUB adds reading positions and sometimes an opening document.
    # A measured pair for this edition is more useful than a fixed ratio.
    extra = current["kepub"] - current["epub"] if "kepub" in current and "epub" in current else (
        550 + round(markup * .15))
    estimates = {}
    for quality in PRESETS:
        if saved == quality and "epub" in current:
            size = current["epub"]
        else:
            size = base + fonts[quality] + _images(book, images, quality)
        estimates[quality] = dict(epub=size, kepub=max(1, size + extra))
    estimates[saved].update(current)
    return dict(quality=saved, current=current, estimates=estimates)
