"""Per-project organization stays independent of editions, backups and exports."""
from __future__ import annotations

import unicodedata
from typing import Literal
from uuid import uuid4

from pydantic import Field, field_validator

from backend.models import StrictModel
from backend.storage import atomic_json, book_dir


class Membership(StrictModel):
    revision: str = Field(default="", max_length=32)
    status: Literal["auto", "want", "reading", "finished"] = "auto"
    collections: list[str] = Field(default_factory=list, max_length=24)

    @field_validator("collections")
    @classmethod
    def names(cls, items):
        result = {}
        for name in items:
            name = unicodedata.normalize("NFC", " ".join(name.split()))
            if not 1 <= len(name) <= 60 or any(unicodedata.category(c) in {"Cc", "Cs"} for c in name):
                raise ValueError("Use 1 to 60 characters for a collection name.")
            result.setdefault(name.casefold(), name)
        return list(result.values())


def read(book_id):
    file = book_dir(book_id) / "shelf.json"
    try:
        return Membership.model_validate_json(file.read_bytes()).model_dump()
    except FileNotFoundError:
        return None


def save(book_id, request):
    current = read(book_id)
    if request.revision != (current["revision"] if current else ""):
        raise ValueError("This book was organized in another window. Refresh the library and try again.")
    result = request.model_dump()
    result["revision"] = uuid4().hex
    atomic_json(book_dir(book_id) / "shelf.json", result)
    return result
