"""Render a validated local download without opening publication HTML in the browser."""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field

from backend.models import StrictModel
from backend.storage import ROOT, book_dir

SIZES = {"compact": (360, 740), "large": (758, 1024)}


class FilePosition(StrictModel):
    # KEPUB can prepend a synthetic title sheet. The rest of the validated
    # reading spine has the same order, so count sections from the end.
    remaining: int = Field(ge=1, le=1000000)
    progress: float = Field(ge=0, le=1)


class Screen(StrictModel):
    version: str = Field(max_length=64)
    format: Literal["epub", "kepub"]
    size: Literal["compact", "large"] = "compact"
    enlarged: bool = False
    source: int = Field(ge=1, le=1500)
    side: Optional[Literal["left", "right"]] = None
    position: Optional[FilePosition] = None
    screen: Optional[int] = Field(default=None, ge=1, le=1000000)


def preview(book, request):
    if (request.version != book["updated_at"] or book.get("validation", {}).get("status") != "passed"
            or request.format not in book.get("exports", {})):
        raise ValueError("Save and export this edition before opening the file preview.")
    suffix = ".kepub.epub" if request.format == "kepub" else ".epub"
    path = book_dir(book["id"]) / "exports" / ("book" + suffix)
    if not path.is_file():
        raise ValueError("Export this format again to preview it.")
    # Keep MuPDF in a short-lived process, as in the extraction worker.
    result = subprocess.run([sys.executable, "-m", "backend.screens", str(path)], cwd=ROOT,
                            input=request.model_dump_json(), capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise ValueError("Could not render this screen. Your downloads are unchanged.")
    return json.loads(result.stdout)


def source_target(path: Path, source: int, side=None) -> str:
    with zipfile.ZipFile(path) as archive:
        nav = ET.fromstring(archive.read("EPUB/nav.xhtml"))
    pages = nav.find(".//{*}nav[@{http://www.idpf.org/2007/ops}type='page-list']")
    # A joined paragraph may own multiple source pages. The label identifies
    # the page, while the fragment identifies the shared destination. KEPUB
    # encloses labels in reading-position spans.
    target = "EPUB/cover.xhtml"
    closest = 0
    for link in (pages if pages is not None else nav).findall(".//{*}a"):
        href = link.get("href", "")
        _, separator, fragment = href.rpartition("#page-")
        if not separator or not fragment.isdecimal():
            continue
        label = "".join(link.itertext()).strip()
        number = int(label if pages is not None and label.isdecimal() else fragment)
        if closest < number <= source:
            closest, target = number, "EPUB/" + href
    # Each split spread has one page-list entry. Only advance if the saved
    # file itself contains both halves in adjacent spine documents. The cover
    # can move the pair and the direction can reverse it.
    match = re.fullmatch(r"EPUB/sheet-([0-9]+)\.xhtml#page-" + str(source), target)
    if side and match:
        following = f"EPUB/sheet-{int(match[1]) + 1}.xhtml"
        other = "right" if side == "left" else "left"
        with zipfile.ZipFile(path) as archive:
            def has_half(filename, half):
                try:
                    root = ET.fromstring(archive.read(filename))
                except KeyError:
                    return False
                images = root.findall(".//{*}img")
                return len(images) == 1 and images[0].get("src") == f"images/page-{source}-{half}.png"

            if has_half(target.split("#")[0], other) and has_half(following, side):
                return following
    return target


def link_regions(boxes, rtl=False):
    """Read rows from the top and join touching fragments of one printed link."""
    rows = []
    for rect, target in sorted(boxes, key=lambda item: item[0].y0):
        if rows:
            top = rows[-1][0][0]
            if top.y1 - rect.y0 >= min(top.height, rect.height) * .6:
                rows[-1].append((rect, target))
                continue
        rows.append([(rect, target)])
    for row in rows:
        merged = []
        for rect, target in sorted(row, key=lambda item: item[0].x0):
            if merged and merged[-1][1] == target and abs(rect.x0 - merged[-1][0].x1) <= 1:
                merged[-1] = (merged[-1][0] | rect, target)
            else:
                merged.append((rect, target))
        yield from reversed(merged) if rtl else merged


def render(path: Path, request: Screen):
    import pymupdf
    width, height = SIZES[request.size]
    with pymupdf.open(path) as doc:
        doc.layout(width=width, height=height, fontsize=22 if request.enlarged else 16)
        if request.screen is not None:
            number = request.screen - 1
        elif request.position and request.position.remaining <= doc.chapter_count:
            section = doc.chapter_count - request.position.remaining
            last = max(0, doc.chapter_page_count(section) - 1)
            number = doc.page_number_from_location((section, round(last * request.position.progress)))
        else:
            # Older editions can have non-rendered page markers. Resolve the
            # owning spine document before falling back to the first screen.
            target = source_target(path, request.source, request.side)
            # A fixed sheet is its own spine document. Resolving an image
            # anchor at its bottom edge can jump one screen too far.
            if target.startswith("EPUB/sheet-"):
                target = target.split("#")[0]
            number = doc.resolve_link(target)[0]
            if number < 0:
                number = doc.resolve_link(target.split("#")[0])[0]
        number = min(max(0, number), len(doc) - 1)
        page = doc[number]
        chapter, offset = doc.location_from_page_number(number)
        position = dict(remaining=doc.chapter_count - chapter,
                        progress=offset / max(1, doc.chapter_page_count(chapter) - 1))
        boxes = []
        for link in page.get_links():
            if link["kind"] == pymupdf.LINK_GOTO and 0 <= link.get("page", -1) < len(doc):
                rect = link["from"] & page.rect
                if not rect.is_empty:
                    boxes.append((rect, (link["page"], link.get("to"))))
        direction = next((unicodedata.bidirectional(c) for c in page.get_text() if c.isalpha()), "L") if boxes else "L"
        links = [dict(screen=target[0] + 1, x=rect.x0 / width, y=rect.y0 / height,
                      width=rect.width / width, height=rect.height / height)
                 for rect, target in link_regions(boxes, rtl=direction in ("R", "AL"))]
        pixels = page.get_pixmap(colorspace=pymupdf.csGRAY)
        return dict(screen=number + 1, total=len(doc), links=links, position=position,
                    image="data:image/png;base64," + base64.b64encode(pixels.tobytes("png")).decode())


if __name__ == "__main__":
    print(json.dumps(render(Path(sys.argv[1]), Screen.model_validate_json(sys.stdin.read()))))
