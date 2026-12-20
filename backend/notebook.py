"""Personal reading notes belong to the project and survive edition changes."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, StrictInt, field_validator

from backend.models import StrictModel
from backend.storage import atomic_json, book_dir

LIMIT = 300


class Version(StrictModel):
    revision: StrictInt = Field(ge=0)
    updated_at: str = Field(min_length=1, max_length=64)


class Note(Version):
    note: str = Field(max_length=1200)

    @field_validator("note")
    @classmethod
    def plain_text(cls, text):
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ").strip()
        if _units(text) > 1200:
            raise ValueError("Shorten this note to 1,200 characters.")
        if re.search(r"[\x00-\x09\x0b-\x1f\x7f\ufffe\uffff]", text):
            raise ValueError("Use plain text for your note.")
        return text


class Mark(Note):
    note: str = Field(default="", max_length=1200)
    kind: Literal["bookmark", "passage"]
    chapter_id: str = Field(min_length=1, max_length=100)
    block_id: str = Field(min_length=1, max_length=100)
    start: StrictInt = Field(default=0, ge=0, le=400000)
    quote: str = Field(default="", max_length=1800)

    @field_validator("quote")
    @classmethod
    def valid_quote(cls, text):
        if re.search(r"[\x00-\x08\x0b-\x1f\x7f\ufffe\uffff]", text):
            raise ValueError("Choose a passage without control characters.")
        return text


def _units(text):
    return len(text.encode("utf-16-le")) // 2


def _fingerprint(block):
    # A new paragraph can reuse an old ID after a rebuild.
    return hashlib.sha256((block.get("text") or "").encode()).hexdigest()


def _side(block):
    for side in ("left", "right"):
        if block.get("src") == f"page-{block['source_page']}-{side}.png":
            return side
    return None


def _entry(book, request):
    pairs = [(c, b) for c in book.get("chapters", []) if c["id"] == request.chapter_id
             for b in c["blocks"] if b["id"] == request.block_id]
    if len(pairs) != 1:
        raise HTTPException(409, "This passage has moved. Reopen the book and select it again.")
    chapter, block = pairs[0]
    text = block.get("text", "")
    quote = request.quote
    # Browser selections use UTF-16. Reject offsets in the middle of a surrogate.
    try:
        encoded = text.encode("utf-16-le")
        offset = request.start * 2
        tail = encoded[offset:].decode("utf-16-le") if offset <= len(encoded) else None
    except UnicodeDecodeError:
        tail = None
    if tail is None or (request.kind == "bookmark" and quote):
        raise HTTPException(422, "Choose a position on this page.")
    if request.kind == "passage" and (
        not quote.strip() or _units(quote) > 1800 or not tail.startswith(quote)
    ):
        raise HTTPException(422, "Select a shorter passage from one saved paragraph.")
    return dict(id=uuid.uuid4().hex, kind=request.kind, chapter_id=chapter["id"],
                chapter_title=chapter["title"], block_id=block["id"], page=block["source_page"],
                end_page=block.get("source_end_page") or block["source_page"], side=_side(block),
                start=request.start, fingerprint=_fingerprint(block), quote=quote, note=request.note)


def _destination(entry, candidates):
    # Keep selections as saved. Relink an edited passage only when it still
    # occurs exactly once in a block covering the same original PDF page span.
    found = None
    quote = entry["quote"]
    for chapter, block in candidates:
        if _side(block) != entry["side"]:
            continue
        if (chapter["id"] == entry["chapter_id"] and block["id"] == entry["block_id"]
                and _fingerprint(block) == entry["fingerprint"]):
            return dict(chapterId=chapter["id"], blockId=block["id"], start=entry["start"])
    if quote:
        for chapter, block in candidates:
            if _side(block) != entry["side"]:
                continue
            text = block.get("text", "")
            at = text.find(quote)
            if at >= 0:
                if found or text.find(quote, at + 1) >= 0:
                    return None
                found = dict(chapterId=chapter["id"], blockId=block["id"], start=_units(text[:at]))
    return found


def read(book, expected=None):
    path = book_dir(book["id"]) / "notebook.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {"revision": 0, "entries": []}
    except (OSError, ValueError) as exc:
        raise HTTPException(500, "Could not read this notebook. Your file was left in place.") from exc
    if expected:
        if book["updated_at"] != expected.updated_at:
            raise HTTPException(409, "This book has changed. Reopen it before changing your notebook.")
        if data["revision"] != expected.revision:
            raise HTTPException(409, "The notebook changed in another window. Reopen it to see the latest notes.")
    return data


def view(book, data):
    spans = {}
    if data["entries"]:
        for chapter in book.get("chapters", []):
            for block in chapter["blocks"]:
                page = block["source_page"]
                key = (page, block.get("source_end_page") or page)
                spans.setdefault(key, []).append((chapter, block))
    entries = []
    for item in data["entries"]:
        match = _destination(item, spans.get((item["page"], item["end_page"]), []))
        entries.append({k: v for k, v in item.items() if k != "fingerprint"} | {"target": match})
    return dict(revision=data["revision"], entries=entries)


def change(book, request, entry_id=None):
    data = read(book, request)
    entries = data["entries"]
    if entry_id is None:
        item = _entry(book, request)
        target = dict(chapterId=item["chapter_id"], blockId=item["block_id"], start=item["start"])
        if any(e["target"] == target and e["kind"] == item["kind"] and e["quote"] == item["quote"]
               for e in view(book, data)["entries"]):
            raise HTTPException(409, "Already in your notebook. Edit the existing note instead.")
        if len(entries) >= LIMIT:
            raise HTTPException(409, f"This notebook holds {LIMIT} entries. Remove an entry to make room.")
        entries.append(item)
    else:
        entry = next((e for e in entries if e["id"] == entry_id), None)
        if entry is None:
            raise HTTPException(404, "That entry is no longer in your notebook.")
        if isinstance(request, Note):
            entry["note"] = request.note
        else:
            entries.remove(entry)
    data["revision"] += 1
    result = view(book, data)
    atomic_json(book_dir(book["id"]) / "notebook.json", data)
    return result
