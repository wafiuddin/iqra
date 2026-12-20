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


def _note_marker(line):
    """Return the number and whether the PDF isolates it in its own run."""
    runs = line["runs"]
    if (len(runs) > 1 and re.fullmatch(r"[1-9]\d{0,3}", runs[0]["text"])
            and re.match(r"^\d+\s+\S", line["text"])):
        return runs[0]["text"], True
    # Do not interpret a year at the start of a citation as a new note.
    match = re.match(r"^([1-9][0-9]{0,2})[.)]?\s+\S", line["text"])
    return (match[1] if match else None), False


def _note_rule(drawings, first, width):
    """A thin visible stroke just above a lone note can confirm the boundary."""
    left, top = first["bbox"][:2]
    size = first["size"]
    for drawing in drawings:
        rect = fitz.Rect(drawing["rect"])
        if (drawing["type"] == "s" and len(drawing["items"]) == 1 and drawing["items"][0][0] == "l"
                and drawing["stroke_opacity"] > .5 and drawing["color"] and min(drawing["color"]) < .85
                and drawing["width"] <= 1.5 and rect.height <= 1 and 3 * size <= rect.width <= width * .65
                and abs(rect.x0 - left) <= 3 and 0 < top - rect.y1 <= 2 * size):
            return True
    return False


def _confirmed_plain_notes(body, notes, body_size, height, drawings, width):
    """Without a dedicated number run, corroborate the complete native band."""
    numbers = list(notes)
    references = []
    for row in body:
        for i, run in enumerate(row["runs"]):
            if run.get("superscript"):
                # A raised power on a number or short unit is weak evidence.
                if not i or not re.search(r'(?:[^\W\d_]{3}|[.!?,;:"”’»)])$', row["runs"][i - 1]["text"]):
                    return False
                references.append(run["text"])
    if references != numbers or any(int(b) != int(a) + 1 for a, b in zip(numbers, numbers[1:])):
        return False
    first = notes[numbers[0]][0]
    left, top = first["bbox"][:2]
    size = first["size"]
    if top < height * .55 or top - body[-1]["bbox"][3] < body_size * .8:
        return False
    if len(notes) == 1 and not _note_rule(drawings, first, width):
        return False
    # Do not move a separate caption or footer along with the final note.
    previous_top = None
    for group in notes.values():
        if abs(group[0]["bbox"][0] - left) > 3:
            return False
        for row in group:
            x, y = row["bbox"][:2]
            if (abs(row["size"] - size) > 1 or not -3 <= x - left <= 4 * size
                    or (previous_top is not None and not .7 * size <= y - previous_top <= 2.6 * size)):
                return False
            previous_top = y
    return True


def _hanging_number(group, row):
    """A date or measurement can wrap onto an indented line of a note."""
    first, previous = group[0], group[-1]
    size = first["size"]
    x, y = row["bbox"][:2]
    return (re.match(r"^\d{1,3}\s+[^\W\d_]", row["text"])
            and re.search(r"[^\W\d_]$", previous["text"])
            and .55 * size <= x - first["bbox"][0] <= 2.5 * size
            and .8 * size <= y - previous["bbox"][1] <= 1.9 * size
            and all(abs(line["size"] - size) < .65 and not line.get("_ocr")
                    and not line.get("_logical") and line.get("dir", (0, 0))[0] > .99
                    for line in (first, previous, row)))


def split_notes(lines, body_size, height, *, drawings=(), width=0):
    """Separate a small-type note band only with unique matching superscripts."""
    # Only inspect the trailing small type. A numbered caption in the middle
    # of the page cannot disqualify a genuine footnote further down.
    start = None
    for i in reversed(range(len(lines))):
        row = lines[i]
        if row["bbox"][1] <= height * .3 or row["size"] > body_size * .85:
            break
        number, separate = _note_marker(row)
        if number:
            # A detached numbered caption may itself be the last small line
            # before the note rule. Keep it with the body unless referenced.
            if (start == i + 1 and not separate
                    and lines[start]["bbox"][1] - row["bbox"][3] > 1.5 * body_size
                    and (abs(lines[start]["bbox"][0] - row["bbox"][0]) > 3 * body_size
                         or _note_rule(drawings, lines[start], width))
                    and not any(r.get("superscript") and r["text"] == number
                                for line in lines[:i] for r in line["runs"])):
                break
            start = i
    if not start:
        return lines, []
    body = lines[:start]
    references = collections.Counter(r["text"] for l in body for r in l["runs"] if r.get("superscript"))
    notes = {}
    plain = False
    for line in lines[start:]:
        number, separate = _note_marker(line)
        if (number and not separate and notes and (not references[number] or number in notes)
                and _hanging_number(group, line)):
            number = None
        if number:
            if references[number] != 1 or number in notes:
                return lines, []
            plain = plain or not separate
            group = notes[number] = []
        group.append(line)
    if plain and (any(l.get("_ocr") or l.get("_logical") or l.get("dir", (0, 0))[0] < .99 for l in lines)
                  or not _confirmed_plain_notes(body, notes, body_size, height, drawings, width)):
        return lines, []
    return body, list(notes.items())


def recover_note_band(lines, body_size, height, *, drawings, width):
    """Retry a ruled page when its notes appear to dominate the font count."""
    unchanged = lines, [], body_size
    if len(drawings) != 1 or any(row.get("_ocr") or row.get("_logical")
                                  or row.get("dir", (0, 0))[0] < .99 for row in lines):
        return unchanged
    rule = fitz.Rect(drawings[0]["rect"])
    start = next((i for i, row in enumerate(lines) if row["bbox"][1] > rule.y1), None)
    if (not start or lines[start - 1]["bbox"][3] >= rule.y0 or abs(lines[start]["size"] - body_size) > .65
            or not _note_rule(drawings, lines[start], width)):
        return unchanged

    # Require ordinary prose and at least two independent reference lines
    # in the same larger type. One display heading cannot set a new body size.
    prose = [row for row in lines[:start] if body_size * 1.18 <= row["size"] <= body_size * 1.6
             and len(re.findall(r"[^\W\d_]{2,}", row["text"])) >= 4
             and not any(run.get("bold") for run in row["runs"])]
    marked = [row for row in prose if any(run.get("superscript") for run in row["runs"])]
    if len(marked) < 2 or len(prose) == len(marked):
        return unchanged
    size = round(marked[0]["size"] * 2) / 2
    if any(abs(row["size"] - size) > .65 or abs(row["bbox"][0] - marked[0]["bbox"][0]) > size
           for row in prose):
        return unchanged

    # Corroborate the complete band even for separately typeset markers.
    body, notes = split_notes(lines, size, height, drawings=drawings, width=width)
    if (len(notes) < 2 or len(body) != start
            or not _confirmed_plain_notes(body, dict(notes), size, height, drawings, width)):
        return unchanged
    return body, notes, size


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
