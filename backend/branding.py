"""Retain compact outlined marks on sparse title pages as source artwork."""
from __future__ import annotations

from typing import Any, Optional

import pymupdf as fitz


def title_page_mark(page: Any, lines: list[dict], drawings: list[dict], body_size: float,
                    *, recognized: bool, page_image: bool, layered: bool = False) -> Optional[dict]:
    """Find a separated lower wordmark using layout, never publisher names.

    This intentionally excludes raster scans, dense text, native publisher
    paragraphs, and ordinary lower-page credits. The retained crop comes from
    original vectors; OCR supplies accessible text only.
    """
    if not (recognized or layered) or page_image or page.number >= 12 or not 3 <= len(lines) <= 14:
        return None
    width, height = page.rect.width, page.rect.height
    if sum(len(line["text"].split()) for line in lines) > 90:
        return None
    title = [line for line in lines if line["bbox"][1] < height * .4
             and line["size"] >= max(20, body_size * 1.6)
             and abs((line["bbox"][0] + line["bbox"][2]) / 2 - width / 2) < width * .15]
    if not title:
        return None
    limit = height * (.95 if layered else .92)
    lower = [line for line in lines if line["bbox"][1] > height * .65 and line["bbox"][3] < limit]
    if not 1 <= len(lower) <= 4 or sum(len(line["text"].split()) for line in lower) > 16:
        return None
    upper = [line for line in lines if line not in lower]
    top = min(line["bbox"][1] for line in lower)
    if top - max(line["bbox"][3] for line in upper) < height * .12:
        return None
    # All lower content must be an isolated compact group; do not crop a piece
    # from a wider illustration or from a page with unrelated lower text.
    paths = [fitz.Rect(drawing["rect"]) for drawing in (page.get_drawings() if layered else drawings)
             if drawing.get("fill") is not None and fitz.Rect(drawing["rect"]).y0 > height * .65
             and fitz.Rect(drawing["rect"]).y1 < limit and page.rect.contains(fitz.Rect(drawing["rect"]))]
    if len(paths) < 3:
        return None
    bounds = fitz.Rect(paths[0])
    for rect in paths[1:]:
        bounds |= rect
    if (not width * .08 <= bounds.width <= width * .65 or bounds.height > height * .10
        or abs((bounds.x0 + bounds.x1) / 2 - width / 2) > width * .10):
        return None
    overlap = any((fitz.Rect(left["bbox"]) & fitz.Rect(right["bbox"])).height > min(
                  fitz.Rect(left["bbox"]).height, fitz.Rect(right["bbox"]).height) * .2
                  for i, left in enumerate(lower) for right in lower[i + 1:])
    heights = [rect.height for rect in paths if rect.height > 2]
    mixed_design = heights and max(heights) > min(heights) * 1.8
    if not (overlap or mixed_design):
        return None
    crop = (bounds + (-3, -3, 3, 3)) & page.rect
    if any(not crop.contains(fitz.Rect(line["bbox"])) for line in lower) and not (
            layered and all(bounds.intersects(fitz.Rect(line["bbox"])) for line in lower)):
        return None
    # A hidden recognition layer can transcribe a stylized emblem as gibberish.
    # Use its readable publisher credit for alt text when present.
    credits = [line for line in lower if len(line["text"].split()) >= 2] if layered else []
    text = " ".join(line["text"].strip() for line in sorted(credits or lower, key=lambda line: (line["bbox"][1], line["bbox"][0])))
    return {"rect": crop, "lines": lower, "text": text}
