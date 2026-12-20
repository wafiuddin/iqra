"""Render a validated local download without opening publication HTML in the browser."""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field

from backend.models import StrictModel
from backend.storage import ROOT, book_dir

SIZES = {"compact": (360, 740), "large": (758, 1024)}


class Screen(StrictModel):
    version: str = Field(max_length=64)
    format: Literal["epub", "kepub"]
    size: Literal["compact", "large"] = "compact"
    enlarged: bool = False
    source: int = Field(ge=1, le=1500)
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


def render(path: Path, request: Screen):
    import pymupdf
    width, height = SIZES[request.size]
    with zipfile.ZipFile(path) as archive:
        nav = ET.fromstring(archive.read("EPUB/nav.xhtml"))
        targets = {}
        for link in nav.findall(".//{*}a"):
            href = link.get("href", "")
            if "#page-" in href:
                targets[int(href.rsplit("-", 1)[1])] = "EPUB/" + href
    with pymupdf.open(path) as doc:
        doc.layout(width=width, height=height, fontsize=22 if request.enlarged else 16)
        if request.screen is not None:
            number = request.screen - 1
        else:
            # Older editions can have non-rendered page markers. Resolve the
            # owning spine document before falling back to the first screen.
            source = max((n for n in targets if n <= request.source), default=None)
            target = targets.get(source, "EPUB/cover.xhtml")
            # A fixed sheet is its own spine document. Resolving an image
            # anchor at its bottom edge can jump one screen too far.
            if target.startswith("EPUB/sheet-"):
                target = target.split("#")[0]
            number = doc.resolve_link(target)[0]
            if number < 0:
                number = doc.resolve_link(target.split("#")[0])[0]
        number = min(max(0, number), len(doc) - 1)
        page = doc[number]
        links = []
        for link in page.get_links():
            if link["kind"] == pymupdf.LINK_GOTO and 0 <= link.get("page", -1) < len(doc):
                rect = link["from"] & page.rect
                if not rect.is_empty:
                    links.append(dict(screen=link["page"] + 1, x=rect.x0 / width, y=rect.y0 / height,
                                      width=rect.width / width, height=rect.height / height))
        pixels = page.get_pixmap(colorspace=pymupdf.csGRAY)
        return dict(screen=number + 1, total=len(doc), links=links,
                    image="data:image/png;base64," + base64.b64encode(pixels.tobytes("png")).decode())


if __name__ == "__main__":
    print(json.dumps(render(Path(sys.argv[1]), Screen.model_validate_json(sys.stdin.read()))))
