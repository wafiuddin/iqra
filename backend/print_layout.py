"""Evidence for common print layouts. Decline ambiguous matches without dropping text."""
from __future__ import annotations

import collections
import re

import pymupdf as fitz


def paper_mask(drawing):
    return (drawing.get("type") == "f" and drawing.get("fill") and min(drawing["fill"]) >= .99
            and drawing.get("fill_opacity", 1) == 1 and len(drawing["items"]) == 1
            and drawing["items"][0][0] == "re")


def visible_link(page):
    """Print files can carry leftover clickable rectangles on blank paper."""
    for link in page.get_links():
        box = fitz.Rect(link["from"]) & page.rect
        if box.is_empty:
            continue
        scale = min(1, 512 / max(box.width, box.height))
        pixels = page.get_pixmap(clip=box, matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY)
        if min(pixels.samples, default=255) < 255:
            return True
    return False


def masked_blank(page, lines, drawings):
    """White paper with hidden margin text under an opaque print mask."""
    if not lines or not drawings or len(lines) > 5:
        return False
    masks = [fitz.Rect(d["rect"]) for d in drawings if paper_mask(d)]
    if not masks or not all(any(r.contains(fitz.Rect(line["bbox"])) for r in masks) for line in lines):
        return False
    if not all(line["bbox"][3] < page.rect.height * .15 or line["bbox"][1] > page.rect.height * .85 for line in lines):
        return False
    # A visible illustration or other ink anywhere on the page rules out omission.
    scale = min(1, 1000 / max(page.rect.width, page.rect.height))
    return min(page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY).samples) == 255


def photo_captions(images, lines, width, height):
    """Return an ordered list of photo/label pairs only for unambiguous plates."""
    if not images or not lines or len(images) > 6 or len(lines) > 40:
        return []
    paired = []
    pending = list(lines)
    for image in sorted(images, key=lambda item: item["bbox"][1]):
        rect = fitz.Rect(image["bbox"])
        if rect.width < width * .35 or rect.height < height * .12:
            return []
        possible = []
        for line in pending:
            x, y = line["dir"]
            box = fitz.Rect(line["bbox"])
            if x > .99 and abs(box.x0 - rect.x0) < 8 and box.y0 >= rect.y1 - 1:
                possible.append((box.y0 - rect.y1, 0, line))
            elif y < -.99 and abs(box.y1 - rect.y1) < 8 and box.x0 >= rect.x1 - 1:
                possible.append((box.x0 - rect.x1, 90, line))
        if not possible:
            return []
        gap, angle, first = min(possible, key=lambda item: item[0])
        if gap > first["size"] * 2 or not re.match(r"^(?:plate|photo(?:graph)?|fig(?:ure)?\.?|illustration)\s*\d+\b", first["text"], re.I):
            return []
        group = [l for l in pending if l["block"] == first["block"] and l["dir"] == first["dir"]]
        if any(rect.intersects(fitz.Rect(l["bbox"])) for l in group):
            return []
        for line in group:
            pending.remove(line)
        paired.append((rect, angle, group))
    # A group portrait may have a separate identification key after the caption.
    if (pending and len(paired) == 1 and not angle
            and re.match(r"^(?:from )?(?:left to right|right to left|front row)\b", pending[0]["text"], re.I)
            and all(l["block"] == pending[0]["block"] and l["dir"] == first["dir"]
                    and l["bbox"][1] >= group[-1]["bbox"][3] and abs(l["size"] - first["size"]) < 1
                    for l in pending)):
        group.extend(pending)
        pending = []
    # Leave unpaired body paragraphs to ordinary reflow.
    return [] if pending else paired


def split_notes(lines, body_size, height):
    """Separate a small-type note band only with unique matching superscripts.

    An ordinal or a power alone is insufficient. Require a separate numbered
    lead-in, a smaller type size throughout the band and a reference above it.
    """
    def marker(line):
        runs = line["runs"]
        if (len(runs) > 1 and re.fullmatch(r"[1-9]\d{0,3}", runs[0]["text"])
                and re.match(r"^\d+\s+\S", line["text"])):
            return runs[0]["text"]
        return None

    start = next((i for i, l in enumerate(lines) if l["bbox"][1] > height * .3
                  and l["size"] <= body_size * .85 and marker(l)), None)
    if not start or any(l["size"] > body_size * .85 for l in lines[start:]):
        return lines, []
    body = lines[:start]
    references = collections.Counter(r["text"] for l in body for r in l["runs"] if r.get("superscript"))
    notes = {}
    for line in lines[start:]:
        number = marker(line)
        if number:
            if references[number] != 1 or number in notes:
                return lines, []
            group = notes[number] = []
        group.append(line)
    return body, list(notes.items())


def note_continuation(page, body, notes, previous):
    """Find text below a footnote rule before the next sequential marker."""
    if not notes or not previous or not body:
        return []
    number, group = notes[0]
    # page.number is zero-based, so it equals the preceding physical page.
    if previous["id"] != f"note-{page.number}-{int(number) - 1}":
        return []
    first = group[0]
    size = first["size"]
    if abs(body[-1]["size"] - size) > .65:
        return []
    for drawing in page.get_drawings():
        rule = fitz.Rect(drawing["rect"])
        if (rule.height > 1 or rule.width < 3 * size or rule.width > page.rect.width * .65
                or abs(rule.x0 - first["bbox"][0]) > 3 or rule.y0 < page.rect.height * .35):
            continue
        band = [line for line in body if line["bbox"][1] > rule.y1]
        if (band and len(band) < len(body) and body[-len(band):] == band
                and band[0]["bbox"][1] - rule.y1 < size * 2
                and 0 <= first["bbox"][1] - band[-1]["bbox"][3] < size * 2
                and all(abs(line["size"] - size) < .65 for line in band)
                and not re.match(r"^\d+\s", band[0]["text"])):
            return band
    return []
