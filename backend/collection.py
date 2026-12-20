"""Inventory files only on request. Package completed downloads without rebuilding."""
import os
from pathlib import Path
import re
import tempfile
from typing import Literal
import zipfile

from pydantic import Field

from backend import storage
from backend.models import StrictModel


class Bundle(StrictModel):
    format: Literal["epub", "kepub"]
    ids: list[str] = Field(min_length=1, max_length=200)


def usage():
    rows = []
    for root in storage.BOOKS.iterdir():
        if not re.fullmatch("[a-f0-9]{32}", root.name) or root.is_symlink() or not (root / "book.json").is_file():
            continue
        row = dict(id=root.name, source=0, current=0, undo=0)
        for folder, _, files in os.walk(root):
            for name in files:
                item = Path(folder) / name
                part = item.relative_to(root).parts[0]
                kind = ("source" if item == root / "source.pdf" else "undo"
                        if re.fullmatch(r"\.edition-(legacy|[0-9a-f]{32})", part) else "current")
                try:
                    row[kind] += item.lstat().st_size
                except FileNotFoundError:
                    continue  # An edition swap can finish during a measurement.
        row["total"] = row["source"] + row["current"] + row["undo"]
        rows.append(row)
    return {"books": rows, "total": sum(row["total"] for row in rows)}


def eligible(book, fmt):
    return (book.get("status") == "ready" and not book.get("error")
            and book.get("batch_status") in (None, "complete")
            and book.get("validation", {}).get("status") == "passed"
            and fmt in book.get("exports", {}))


def package(books, fmt):
    suffix = ".kepub.epub" if fmt == "kepub" else ".epub"
    stream = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
            used = set()
            for book in books:
                path = storage.book_dir(book["id"]) / "exports" / ("book" + suffix)
                if not eligible(book, fmt) or not path.is_file() or path.is_symlink():
                    continue
                title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '', book["metadata"]["title"]).strip(" .") or "book"
                title = title.encode("utf-8")[:210].decode("utf-8", errors="ignore")
                name = title
                index = 1
                while name.casefold() in used:
                    index += 1
                    name = f"{title} ({index})"
                used.add(name.casefold())
                archive.write(path, name + suffix)
            if not used:
                raise ValueError("No completed downloads are available for this selection.")
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
