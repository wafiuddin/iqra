"""Learn repeated print conventions from the selected pages of a digital book."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

import pymupdf as fitz


def _key(value):
    return "".join(c for c in value.casefold() if c.isalnum())


def nested_chapters(doc, pages, entries, level, body_size):
    """A nested bookmark can denote a footnote. Require a second source."""
    candidates = defaultdict(list)
    for depth, title, n in entries:
        if depth == level + 1 and len(title) <= 500:
            candidates[n].append(title.strip())
    if not candidates:
        return {}
    links = set()
    for info in pages:
        source = info["number"]
        targets = {link["page"] + 1 for link in doc[source - 1].get_links()
                   if link.get("kind") == fitz.LINK_GOTO and link.get("page", -1) >= 0}
        # A contents sheet has several forward destinations. Backlinks and
        # isolated inline references cannot turn a subsection into a chapter.
        forward = {n for n in targets if n > source and n in candidates}
        if len(forward) >= 2:
            links.update(forward)
    result = {}
    for info in pages:
        n = info["number"]
        if n not in links or len(candidates[n]) != 1 or info["page_image"]:
            continue
        title = candidates[n][0]
        printed = re.sub(r"^(?:chapter\s+)?\d+\s*[.:|–—-]?\s*", "", title, flags=re.I)
        headings = sorted((line for line in info["lines"]
                           if line["bbox"][1] < info["height"] * .55 and line["size"] >= body_size * 1.2
                           and len(_key(line["text"])) >= 2), key=lambda line: line["bbox"][1])
        if any(_key(" ".join(h["text"] for h in headings[:i])) in {_key(title), _key(printed)}
               for i in range(1, min(len(headings), 3) + 1)):
            result[n] = title
    return result


def chapter_mark(rect, info, blocks, title):
    """A small centered graphic just above a heading belongs with the title."""
    if not title or not blocks or blocks[0]["type"] != "heading" or not _key(blocks[0]["text"]):
        return False
    if not _key(title).endswith(_key(blocks[0]["text"])):
        return False
    width, height = info["width"], info["height"]
    return (rect.y1 <= blocks[0]["_top"] and rect.y1 < height * .42
            and abs((rect.x0 + rect.x1) / 2 - width / 2) < width * .06
            and rect.height <= height * .22 and rect.width <= width * .40)


def empty_frame(page, drawings):
    """A clipped end of an outlined text box can spill onto the next sheet."""
    if len(drawings) != 4 or page.first_annot or page.get_links():
        return False
    horizontal, vertical = [], []
    for drawing in drawings:
        if (drawing["type"] != "f" or len(drawing["items"]) != 1 or drawing["items"][0][0] != "re"):
            return False
        rect = fitz.Rect(drawing["rect"])
        if rect.height <= 1.5 and rect.width > page.rect.width * .4:
            horizontal.append(rect)
        elif rect.width <= 1.5 and rect.height > page.rect.height * .4:
            vertical.append(rect)
    if len(horizontal) != 2 or len(vertical) != 2:
        return False
    top, bottom = sorted(horizontal, key=lambda rect: rect.y0)
    left, right = sorted(vertical, key=lambda rect: rect.x0)
    return (top.y1 < 0 < bottom.y0 < page.rect.height * .15
            and all(abs(v.y0 - top.y0) <= 2 and abs(v.y1 - bottom.y1) <= 2 for v in vertical)
            and all(abs(h.x0 - left.x0) <= 2 and abs(h.x1 - right.x1) <= 2 for h in horizontal))


def _bullet(drawing, size):
    rect = fitz.Rect(drawing["rect"])
    return (drawing.get("fill") and max(drawing["fill"]) < .6
            and .14 * size <= rect.width <= .55 * size
            and abs(rect.width - rect.height) < size * .08
            and [item[0] for item in drawing["items"]] == ["c"] * 4)


def list_candidates(lines, drawings):
    """Look for small filled circles just left of ordinary horizontal text."""
    if not lines or not drawings or len(drawings) > 100:
        return []
    hits = []
    for line in lines:
        if line.get("_logical") or abs(line["dir"][1]) > .05 or line["text"].startswith(("•", "●", "▪")):
            continue
        x, y, _, bottom = line["bbox"]
        size = line["size"]
        for draw in drawings:
            rect = fitz.Rect(draw["rect"])
            if (size * .2 < x - rect.x1 < size * 1.5 and y < (rect.y0 + rect.y1) / 2 < bottom
                    and _bullet(draw, size)):
                hits.append(line)
                break
    return hits


def mark_lists(pages):
    """Require a recurring layout, even for one item on a continuation sheet."""
    def key(line):
        return round(line["bbox"][0]), round(line["size"])
    counts = Counter(key(line) for info in pages for line in info["bullets"])
    result = []
    for info in pages:
        bullets = [line for line in info["bullets"] if counts[key(line)] >= 2]
        if not bullets:
            continue
        result.append(info["number"])
        for item in bullets:
            item["_drawn_bullet"] = True
        rows = sorted(info["lines"], key=lambda l: l["bbox"][1])
        first = rows.index(min(bullets, key=lambda l: l["bbox"][1]))
        if first:
            above = rows[first - 1]
            gap = rows[first]["bbox"][1] - above["bbox"][3]
            size = rows[first]["size"]
            if (above["text"].isupper() and 3 < len(above["text"]) < 80
                    and .6 * size <= above["size"] <= size and .4 * size < gap < size * 3
                    and abs(sum(above["bbox"][::2]) - info["width"]) < size):
                above["_list_heading"] = True

    # Repeated section labels may also fall at the foot of a page before
    # the list starts overleaf. Protect only a proven label beside a list.
    labels = Counter((row["text"], round(row["size"])) for info in pages
                     for row in info["lines"] if row.get("_list_heading"))
    for i, info in enumerate(pages):
        rows = sorted(info["lines"], key=lambda row: row["bbox"][1])
        for j, row in enumerate(rows):
            if (labels[row["text"], round(row["size"])] < 2 or row.get("_list_heading")
                    or abs(sum(row["bbox"][::2]) - info["width"]) > row["size"]):
                continue
            following = rows[j + 1:j + 3]
            if not following and i + 1 < len(pages):
                following = pages[i + 1]["lines"][:2]
            if any(item.get("_drawn_bullet") for item in following):
                row["_list_heading"] = True
    return result
