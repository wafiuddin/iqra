"""Recognize native running titles with space-separated printed page numbers."""
from collections import defaultdict
import re


_LABEL = re.compile(r"(?:([1-9][0-9]{0,2}) +(.+)|(.+?) +([1-9][0-9]{0,2}))")


def _key(text):
    return " ".join(text.casefold().split())


def _candidate(info, row, size, known):
    x0, y0, x1, y1 = row["bbox"]
    height = info["height"]
    if (not .7 * size <= row["size"] < .98 * size or row.get("_logical") is not None
            or row.get("_ocr") or row["dir"][0] < .99 or abs(row["dir"][1]) > .01
            or any(run.get("superscript") for run in row["runs"])):
        return None
    # The entire margin must be separated from body text, notes and labels.
    if y1 <= .1 * height:
        if any(other is not row and other["bbox"][1] < y1 + 1.5 * size for other in info["lines"]):
            return None
    elif y0 >= .9 * height:
        if any(other is not row and other["bbox"][3] > y0 - 1.5 * size for other in info["lines"]):
            return None
    else:
        return None
    value = row["text"]
    match = _LABEL.fullmatch(value) if len(value) <= 100 else None
    if not match:
        return None
    label = (match[2] or match[3]).strip()
    if len(label.split()) < 2 or sum(c.isalpha() for c in label) < 6 or any(c.isdigit() for c in label):
        return None
    stem = _key(label)
    leading = bool(match[1])
    number = match[1] or match[4]
    if stem not in known:
        # Without a matching PDF credit, require the number at the outer
        # edge on opposite sides of facing pages and a visible space gap.
        outer = x1 < info["width"] / 2 if leading else x0 > info["width"] / 2
        if not (outer and label.isupper() and len(value) - len(label) - len(number) >= 2):
            return None
    offset = int(number) - info["number"]
    return (stem, round((y0 + y1) / (2 * height), 2), round(row["size"], 1), offset), leading


def mark_numbered_margins(pages, body_size, metadata):
    """Mark only labels with consistent folios on nearby selected pages."""
    known = {_key(metadata.get(k) or "") for k in ("title", "author")}
    groups = defaultdict(list)
    for info in pages:
        if (info["scan"] or info["ocr"] or info["page_image"] or info["layered"]
                or info["index_heading"] or info["contents_heading"] or info["illustrated"]):
            continue
        rows = info["lines"]
        if sum(.95 * body_size <= r["size"] <= 1.05 * body_size and len(r["text"].split()) >= 4
               and .1 * info["height"] < r["bbox"][1] < .9 * info["height"]
               for r in rows) < 2:
            continue
        for row in rows:
            candidate = _candidate(info, row, body_size, known)
            if candidate:
                key, leading = candidate
                groups[key].append((info["number"], leading, row))
    for (stem, *_), entries in groups.items():
        numbers = {n for n, _, _ in entries}
        if len(numbers) < 3:
            continue
        if stem not in known:
            leading = sum(front for _, front, _ in entries)
            if (min(leading, len(entries) - leading) < 3
                    or len({bool(n % 2) == front for n, front, _ in entries}) != 1):
                continue
        for n, _, row in entries:
            if sum(i in numbers for i in range(n - 4, n + 5)) >= 3:
                row["_numbered_margin"] = True
