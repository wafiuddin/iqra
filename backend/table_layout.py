"""A single labelled, ruled table between independent bands of native prose."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

import pymupdf as fitz


@dataclass
class Table:
    clip: fitz.Rect
    caption: dict
    alt: str
    before: list[dict]
    after: list[dict]


_LABEL = re.compile(r"^(?:Table|Tabel|Jadual)\s+(?:\d+(?:\.\d+)*[a-z]?|[ivxlcdm]+)\b", re.I)


def identify(page, lines, body_size):
    """Require a verifiable rectangle and unambiguous ownership of every line."""
    if not 7 <= len(lines) <= 350 or page.rotation:
        return None
    labels = [line for line in lines if _LABEL.match(line["text"])]
    if len(labels) != 1:
        return None
    caption = labels[0]
    if (caption["size"] > body_size * 1.2 or len(caption["text"]) > 150
            or any(l["block"] == caption["block"] and l is not caption for l in lines)
            or any(l["dir"][0] < .99 or any(r.get("superscript") for r in l["runs"])
                   or any(unicodedata.bidirectional(c) in ("R", "AL") for c in l["text"]) for l in lines)):
        return None
    # A crop would flatten an active link, form or annotation. Keep the prior
    # layout decisions and any link review warning in those cases.
    if page.get_links() or page.first_annot or page.first_widget:
        return None
    drawings = page.get_drawings()
    rules = sum(len(d["items"]) for d in drawings)
    if not 4 <= rules <= 400 or any((d.get("width") or 0) > 3 for d in drawings):
        return None
    try:
        tables = page.find_tables().tables
    except Exception:
        return None
    if len(tables) != 1:
        return None
    grid = tables[0]
    if not (2 <= grid.col_count <= 10 and 2 <= grid.row_count <= 30):
        return None
    rect = fitz.Rect(grid.bbox)
    clip = rect + (-2, -2, 2, 2)
    if (not page.rect.contains(clip) or rect.width < page.rect.width * .45
            or not rect.x0 < page.rect.width / 2 < rect.x1
            or any(not clip.contains(fitz.Rect(d["rect"])) for d in drawings)):
        return None
    cap = fitz.Rect(caption["bbox"])
    gap = max(rect.y0 - cap.y1, cap.y0 - rect.y1)
    if (gap < 2 or gap > 2 * body_size or cap.x0 < clip.x0 or cap.x1 > clip.x1
            or min(abs(cap.x0 - rect.x0), abs(cap.x0 + cap.x1 - rect.x0 - rect.x1) / 2) > body_size):
        return None

    # Require a complete grid without merged or empty cells. Reject sidebars,
    # partial text at crop edges and an intervening line between label and grid.
    cells = [fitz.Rect(cell) for row in grid.rows for cell in row.cells if cell is not None]
    if len(cells) != grid.col_count * grid.row_count:
        return None
    values = [[] for _ in cells]
    before, after = [], []
    for line in sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])):
        if line is caption:
            continue
        box = fitz.Rect(line["bbox"])
        if box.y1 < min(clip.y0, cap.y0):
            before.append(line)
        elif box.y0 > max(clip.y1, cap.y1):
            after.append(line)
        else:
            owners = [i for i, cell in enumerate(cells) if cell.contains(box)]
            if len(owners) != 1:
                return None
            values[owners[0]].append(line["text"])
    if not all(values) or sum(len(l["text"].split()) >= 4 for l in before + after) < 2:
        return None
    # Give assistive readers the actual text in row order without a second
    # visible copy of the cells. Do not truncate an overlong description.
    n = grid.col_count
    rows = [" | ".join(" ".join(cell) for cell in values[i:i+n]) for i in range(0, len(values), n)]
    alt = "Table. " + ". ".join(rows)
    if len(alt) > 2000:
        return None
    return Table(clip, caption, alt, before, after)


def clear_order(lines, columns):
    """A pair of offset, side-by-side lines also needs a confirmed gutter."""
    for i, left in enumerate(lines):
        for right in lines[i + 1:]:
            if right["bbox"][1] >= left["bbox"][3]:
                break
            a, b = sorted((left, right), key=lambda line: line["bbox"][0])
            if a["bbox"][2] > b["bbox"][0]:
                # Ordinary consecutive lines can have overlapping ascenders.
                if right["bbox"][1] - left["bbox"][1] < .5 * min(left["size"], right["size"]):
                    return False
                continue
            if not columns or not a["bbox"][2] <= columns[0] <= b["bbox"][0]:
                return False
    return True
