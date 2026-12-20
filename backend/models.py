from __future__ import annotations

import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metadata(StrictModel):
    title: str = Field(default="Untitled book", min_length=1, max_length=500)
    author: str = Field(default="", max_length=500)
    language: str = Field(default="en", min_length=2, max_length=35)
    description: str = Field(default="", max_length=10000)

    @field_validator("language")
    @classmethod
    def language_tag(cls, value):
        if not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", value):
            raise ValueError("Use a language tag such as en, ms, zh-Hans, or en-GB.")
        return value


ExportQuality = Literal["compact", "balanced", "original"]


class Settings(StrictModel):
    mode: Literal["auto", "reflow", "facsimile"] = "auto"
    remove_headers: bool = True
    dehyphenate: bool = True
    detect_chapters: bool = True
    include_images: bool = True
    ocr: Literal["auto", "always", "off"] = "auto"
    ocr_language: str = Field(default="auto", max_length=120)
    start_page: int = Field(default=1, ge=1, le=1500)
    end_page: Optional[int] = Field(default=None, ge=1, le=1500)
    cover_page: Optional[int] = Field(default=1, ge=1, le=1500)
    page_direction: Literal["auto", "ltr", "rtl"] = "auto"
    export_quality: ExportQuality = "balanced"
    paragraph_spacing: Literal["indented", "spaced"] = "indented"
    font_family: Literal["serif", "sans-serif"] = "serif"
    alignment: Literal["left", "justify"] = "justify"
    line_height: float = Field(default=1.55, ge=1.1, le=2.2)

    @field_validator("ocr_language")
    @classmethod
    def language_files(cls, value):
        if not re.fullmatch(r"[A-Za-z_]+(?:\+[A-Za-z_]+)*", value):
            raise ValueError("Choose installed OCR language codes, for example eng or eng+msa.")
        return value

    @model_validator(mode="after")
    def page_range(self):
        if self.end_page is not None and self.end_page < self.start_page:
            raise ValueError("The last page must follow the first page.")
        return self


class Run(StrictModel):
    text: str = Field(max_length=200000)
    bold: bool = False
    italic: bool = False
    superscript: bool = False
    note_id: Optional[str] = Field(default=None, pattern=r"^note-[0-9]{1,4}-[0-9]{1,4}$")


class Block(StrictModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    type: Literal["paragraph", "heading", "image", "quote", "list-item", "toc-entry", "index-entry", "footnote"]
    text: str = Field(default="", max_length=200000)
    source_page: int = Field(ge=1, le=1500)
    source_end_page: Optional[int] = Field(default=None, ge=1, le=1500)
    level: Optional[int] = Field(default=None, ge=1, le=6)
    page_label: Optional[str] = Field(default=None, max_length=100)
    target_page: Optional[int] = Field(default=None, ge=1, le=1500)
    src: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_.-]+\.(?:jpg|jpeg|png)$")
    alt: Optional[str] = Field(default=None, max_length=2000)
    image_role: Optional[Literal["publisher-mark", "chapter-mark"]] = None
    runs: Optional[List[Run]] = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def image_source(self):
        if self.source_end_page and self.source_end_page < self.source_page:
            raise ValueError("A paragraph cannot end before its first PDF page.")
        if self.type == "image" and not self.src:
            raise ValueError("Image blocks must reference an existing book image.")
        if self.image_role and self.type != "image":
            raise ValueError("Image roles require an image block.")
        return self


class Chapter(StrictModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    title: str = Field(min_length=1, max_length=500)
    source_page: int = Field(ge=1, le=1500)
    blocks: List[Block] = Field(max_length=50000)


class BookUpdate(StrictModel):
    metadata: Optional[Metadata] = None
    settings: Optional[Settings] = None
    chapters: Optional[List[Chapter]] = Field(default=None, min_length=1, max_length=5000)

    @model_validator(mode="after")
    def unique_ids(self):
        if self.chapters:
            ids = [c.id for c in self.chapters]
            blocks = [b.id for c in self.chapters for b in c.blocks]
            if len(ids) != len(set(ids)) or len(blocks) != len(set(blocks)):
                raise ValueError("Chapter and block IDs must be unique.")
            if not any(c.blocks for c in self.chapters):
                raise ValueError("A book must contain at least one content block.")
        return self


class Reprocess(StrictModel):
    settings: Settings


class ExportRequest(StrictModel):
    format: Literal["epub", "kepub", "both"] = "both"
    quality: Optional[ExportQuality] = None


class CoverSearch(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    author: str = Field(default="", max_length=500)

    @field_validator("title", "author")
    @classmethod
    def clean_query(cls, value, info):
        value = " ".join(value.split())
        if info.field_name == "title" and not value:
            raise ValueError("Enter a book title to search for covers.")
        return value


class CoverSelection(StrictModel):
    cover_id: Optional[int] = Field(default=None, gt=0, lt=10**12, strict=True)
    candidate_id: Optional[str] = Field(default=None, pattern=r"^openlibrary:[0-9]{1,12}$")

    @model_validator(mode="after")
    def one_candidate(self):
        if (self.cover_id is None) == (self.candidate_id is None):
            raise ValueError("Choose one cover suggestion.")
        return self


class PageRetry(StrictModel):
    split_percent: int = Field(default=50, ge=1, le=99, strict=True)
    page: int = Field(ge=1, le=1500)
    mode: Literal["reflow", "ocr", "facsimile", "split"]
    ocr_language: str = Field(default="auto", max_length=120, pattern=r"^[A-Za-z_]+(?:\+[A-Za-z_]+)*$")
    updated_at: str = Field(max_length=64)
