"""Corroborate unlinked contents entries against headings in this edition."""
from __future__ import annotations

from collections import Counter, defaultdict
import re
import unicodedata

from .contents import ROMAN


def _title(text):
    # Keep punctuation and accents. Neither prefixes nor approximate matches
    # are enough to turn printed text into navigation.
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _folio(text):
    value = unicodedata.normalize("NFKC", text or "").strip().upper()
    if re.fullmatch(r"\d{1,4}", value) and int(value):
        return "decimal", int(value)
    if value and value.isascii() and ROMAN.fullmatch(value):
        digits = dict(I=1, V=5, X=10, L=50, C=100, D=500, M=1000)
        numbers = [digits[char] for char in value] + [0]
        return "roman", sum(-a if a < b else a for a, b in zip(numbers, numbers[1:]))
    return None


def _printed_folios(info, body_size):
    # Read the original lines before running-margin cleanup. Ignore chapter
    # numerals in display type and numbers embedded in prose or dates.
    values = set()
    for line in info["lines"]:
        _, top, _, bottom = line["bbox"]
        if line["size"] > body_size * 1.08 or (bottom >= info["height"] * .12 and top <= info["height"] * .88):
            continue
        label = _folio(line["text"].strip(" \t–—-"))
        if label:
            values.add(label)
    return values


def match_printed_contents(chapters, pages, body_size, doc):
    """Fill confirmed target_page values and return contents pages needing review.

    Keep explicit destinations intact even for an excluded page. The reader
    and EPUB generator link only to pages present in the reading order.
    """
    blocks = [block for chapter in chapters for block in chapter["blocks"]]
    rows = [block for block in blocks if block["type"] == "toc-entry"]
    if not rows:
        return []
    included = {n for block in blocks
                for n in range(block["source_page"], block.get("source_end_page", block["source_page"]) + 1)}

    def unresolved():
        return sorted({row["source_page"] for row in rows if row.get("target_page") not in included})

    if all(row.get("target_page") for row in rows):
        return unresolved()
    contents = {row["source_page"] for row in rows}
    info = {page["number"]: page for page in pages}
    headings = defaultdict(list)
    for block in blocks:
        if block["type"] == "heading" and block["source_page"] not in contents:
            headings[_title(block["text"])].append(block)

    # A conflicting outline must not become a guessed link on a second pass.
    outline = defaultdict(set)
    try:
        bookmarks = doc.get_toc()
    except Exception:
        return unresolved()
    for _, title, page in bookmarks:
        outline[_title(title)].add(page)
    folios = {}
    observed = defaultdict(set)
    for number in included - contents:
        if info[number]["ocr"]:
            continue
        folios[number] = _printed_folios(info[number], body_size)
        for label in folios[number]:
            observed[label].add(number)
    counts = Counter(_title(row["text"]) for row in rows)
    groups = defaultdict(list)
    for row in rows:
        key = _title(row["text"])
        label = _folio(row.get("page_label"))
        if not label or not key or counts[key] != 1 or len(headings[key]) != 1:
            continue
        heading = headings[key][0]
        target = heading["source_page"]
        page = info[target]
        if (row.get("target_page") not in (None, target) or (outline[key] and outline[key] != {target})
                or page["ocr"] or info[row["source_page"]]["ocr"]
                or heading.get("_top", page["height"]) >= page["height"] * .5):
            continue
        # Contradictory evidence on this page or elsewhere overrides offsets.
        printed = folios[target]
        if (printed and printed != {label}) or (observed[label] and observed[label] != {target}):
            continue
        if printed:
            row["target_page"] = target
        style, number = label
        groups[style, target - number].append((row, target))

    # With no visible folio, require an independent exact match in the same
    # numbering system and order. Multiple competing offsets are ambiguous.
    ordered = [(style, group) for (style, _), group in groups.items()
               if len(group) >= 2 and all(a[1] < b[1] for a, b in zip(group, group[1:]))]
    offsets = Counter(style for style, _ in ordered)
    for style, group in ordered:
        if offsets[style] == 1:
            for row, target in group:
                row["target_page"] = target
    return unresolved()
