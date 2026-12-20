"""Recognize numbered running rows in scan layers using local page evidence."""
from __future__ import annotations

import re
from collections import defaultdict
from statistics import median

from .contents_matching import _folio


_OCR_DIGITS = str.maketrans({
    "I": "1", "l": "1", "|": "1", "!": "1", "]": "1", "f": "1",
    "O": "0", "J": "3", "B": "8", "&": "8",
})


def _split(row, width):
    """Extract an outside folio and its optional title, including merged rows."""
    left, right = row[0]["bbox"][0], row[-1]["bbox"][2]
    if left > width * .25 and right < width * .75:
        return None
    label_first = left < width - right
    parts = [line["text"].strip() for line in row]
    if not all(parts):
        return None
    if len(parts) == 1 and right - left > width * .12:
        parts = parts[0].split(None, 1) if label_first else parts[0].rsplit(None, 1)
    label = "".join(parts.pop(0 if label_first else -1).split()).strip("~=-–—_«·|")
    title = "".join(ch for ch in "".join(parts).casefold() if ch.isalpha())
    if title in {"part", "book", "volume", "chapter", "section", "appendix"}:
        return None
    # Damaged letters can look like digits within a word. A second number
    # starting its own word is more likely a date, list or contents entry.
    if parts and (len(title) < 4 or parts[-1].endswith((".", "?", "!", "。"))
                  or any(re.search(r"(?<!\w)\d", text) for text in parts)):
        return None
    # Keep years, numbered headings, lists and full sentences out of the pool.
    if not re.fullmatch(r"[0-9IlO|!&\]fBJ]{1,3}\}?|[xivlum]{1,8}", label, re.I):
        return None
    return label, title


def _candidate(page, bottom, size):
    """A single, small band separated from the body by a clear strip of paper."""
    lines = page["lines"]
    width, height = page["width"], page["height"]
    edge = (max if bottom else min)(l["bbox"][3] for l in lines)
    if (bottom and edge < height * .85) or (not bottom and edge > height * .065):
        return None
    row = sorted((l for l in lines if abs(l["bbox"][3] - edge) <= .55 * size),
                 key=lambda l: l["bbox"][0])
    if not row or len(row) > 3 or bottom and len(row) != 1:
        return None
    if any(l["size"] > size * 1.22 or abs(l.get("dir", (1, 0))[1]) > .1 for l in row):
        return None
    if row[-1]["bbox"][2] - row[0]["bbox"][0] > width * (.12 if bottom else .6):
        return None
    others = [l for l in lines if abs(l["bbox"][3] - edge) > .55 * size]
    if not others:
        return None
    gap = (row[0]["bbox"][1] - max(l["bbox"][3] for l in others) if bottom
           else min(l["bbox"][1] for l in others) - max(l["bbox"][3] for l in row))
    if not size * .9 < gap < height * .085:
        return None
    split = _split(row, width)
    if not split:
        return None
    label, title = split
    if not title and not bottom and len(row) == 1 and row[0]["bbox"][2] - row[0]["bbox"][0] > width * .1:
        return None
    return row, label, title


def _plausible(label, expected, title, other_titles):
    """Use OCR confusions only to verify an independently confirmed sequence."""
    kind, number = expected
    if _folio(label) == expected:
        return True
    if kind == "roman":
        # OCR can merge the last two or three strokes. Require the same
        # running title on another page before interpreting those strokes.
        corrected = label.lower().replace("l", "i").replace("u", "ii").replace("m", "iii")
        return bool(title) and title in other_titles and _folio(corrected) == expected
    if number <= 0:
        return False
    digits = str(number)
    if not any(c.isdigit() for c in label) and (title or label not in {"B", "J"}):
        # An isolated letter such as "I" at the start of prose is ambiguous.
        return False
    value = label.rstrip("}")
    return (value.translate(_OCR_DIGITS) == digits or value.replace("&", "") == digits
            or value.replace("B", "3") == digits)


def mark_scan_margins(pages):
    """Tag whole running rows, leaving the printed lines available to navigation."""
    candidates = []
    anchors = defaultdict(list)
    for page in pages:
        if (not page.get("page_image") or page.get("illustrated") or page.get("contents_heading")
                or page.get("index_heading")):
            continue
        sizes = [l["size"] for l in page["lines"] if l["bbox"][2] - l["bbox"][0] > page["width"] * .25
                 and sum(c.isalpha() for c in l["text"]) >= 12 and l["bbox"][1] >= page["height"] * .07]
        if len(sizes) < 2:
            continue
        size = median(sizes)
        n = page["number"]
        for bottom in (False, True):
            candidate = _candidate(page, bottom, size)
            if not candidate:
                continue
            row, label, title = candidate
            candidates.append((n, row, label, title))
            value = _folio(label)
            if value:
                anchors[n].append((value[0], value[1] - n, title))
    for n, row, label, title in candidates:
        # Page numbering can restart between sections. Only count distinct,
        # nearby pages with a constant offset from their physical PDF number.
        local = defaultdict(dict)
        for p in range(n - 12, n + 13):
            for kind, offset, other_title in anchors.get(p, ()):
                local[kind, offset][p] = other_title
        for (kind, offset), nearby in local.items():
            if len(nearby) >= 3 and _plausible(label, (kind, n + offset), title, nearby.values()):
                for line in row:
                    line["_scan_margin"] = True
                break
