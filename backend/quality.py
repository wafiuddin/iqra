"""Local checks at page boundaries, before text is merged across sheets."""
from __future__ import annotations

from collections import Counter
import re
import unicodedata


def _key(text):
    # Ignore the spaces, typographic punctuation and line-end hyphens that
    # reflow intentionally changes. Keep letters, digits and combining marks.
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold()
                   if c.isalnum() or unicodedata.category(c).startswith("M"))


def _fingerprint(rows):
    return "".join(_key(row["text"]) for row in rows)


def _complete(source, blocks):
    result = _fingerprint(blocks)
    if source == result:
        return True
    # Date rows and rosters can legitimately move a label before its value.
    # Require all characters exactly once and check local sequence as well.
    if not result or len(source) != len(result) or Counter(source) != Counter(result):
        return False
    # An ordinary paragraph must stay in the original reading order.
    # Permit reordering only for explicitly identified structured rows.
    if not any(b.get("_structured") for b in blocks):
        return False
    if Counter(re.findall(r"\d+", source)) != Counter(re.findall(r"\d+", result)):
        return False

    def fragments(text):
        return Counter(text[i:i + 5] for i in range(len(text) - 4))

    return sum((fragments(source) - fragments(result)).values()) <= max(8, len(source) * .08)


def check_prose(lines, simple, formatted):
    """Prefer a complete editable candidate. Last resort keeps each source row."""
    source = _fingerprint(lines)
    if not source or _complete(source, formatted):
        return formatted, None
    if _complete(source, simple):
        return simple, "simple"
    return [], "source"


def display_sheet(info, lines, size):
    """Small labels and logos on a designed sheet are easily missed by OCR."""
    if (not info["page_image"] or not info["ocr"] or info["renewed"]
            or not 2 <= len(lines) <= 14 or not all(l.get("_ocr") for l in lines)
            or any(l.get("_rtl_model") or l.get("_logical") for l in lines)
            or sum(len(l["text"]) for l in lines) > 260):
        return False
    prominent = [line for line in lines if line["size"] >= size * 1.3
                 and abs(sum(line["bbox"][::2]) - info["width"]) < info["width"] * .22]
    return len(prominent) >= max(2, len(lines) * .6)


def lost_pages(pages, chapters, omitted):
    """Include sheets represented only by a paragraph or note spanning pages."""
    covered = set(omitted)
    for chapter in chapters:
        for block in chapter["blocks"]:
            start = block["source_page"]
            covered.update(range(start, block.get("source_end_page", start) + 1))
    return [info["number"] for info in pages if info["number"] not in covered]


def uncertain_encoding(text):
    """Ignore an occasional ornamental glyph, flag runs of unmapped characters."""
    if len(text) < 20:
        return False
    broken = sum(c == "\ufffd" or unicodedata.category(c) == "Co" for c in text)
    return broken >= max(6, len(text) * .12)


def order(lines, ordered):
    """A reading-order pass must be a permutation of the accepted rows."""
    return (ordered if len(ordered) == len(lines) and Counter(map(id, lines)) == Counter(map(id, ordered))
            else sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])))
