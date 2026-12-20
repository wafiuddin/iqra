"""Conservative semantic recovery of printed tables of contents.

Destinations come from PDF navigation data. Printed folios alone never justify
inventing a link: unresolved rows remain useful, readable contents entries.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

import pymupdf as fitz


CONTENTS_HEADING = re.compile(r"^(?:table\s+of\s+contents|c\s*o\s*n\s*t\s*e\s*n\s*t(?:\s*s)?|sommaire|table\s+des\s+mati[eè]res|inhalt(?:sverzeichnis)?|[íi]ndice|contenido(?:s)?|目次|目录|目錄)\s*[:.]?$", re.I)
ROMAN = re.compile(r"M{0,4}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})$", re.I)
LEADER = r"(?:[.·…]\s*){2,}"


def _area(rect):
    return max(0, rect.width) * max(0, rect.height)


def _label(text: str) -> bool:
    text = text.strip()
    return bool(text) and len(text) <= 24 and bool(re.fullmatch(r"\d+(?:[–-]\d+)?|[A-Za-z]{1,3}[.-]\d+", text) or ROMAN.fullmatch(text))


def destination_page(document: Any, link: dict) -> Optional[int]:
    """Return a verified one-based internal destination, including /GoTo /FitR.

    Some MuPDF versions expose /FitR actions as LINK_NAMED with a string page.
    Resolve their page-object reference instead of guessing string-page indexing.
    """
    if link.get("kind") == fitz.LINK_GOTO and isinstance(link.get("page"), int):
        target = link["page"]
        return target + 1 if 0 <= target < len(document) else None
    xref = link.get("xref")
    if not isinstance(xref, int) or xref <= 0:
        return None
    try:
        kind, value = document.xref_get_key(xref, "Dest")
        if kind == "null":
            if document.xref_get_key(xref, "A/S") != ("name", "/GoTo"):
                return None
            kind, value = document.xref_get_key(xref, "A/D")
        if kind == "array":
            match = re.match(r"\[\s*(\d+)\s+\d+\s+R\b", value)
            if match:
                page_xref = int(match.group(1))
                return next((index + 1 for index in range(len(document)) if document.page_xref(index) == page_xref), None)
        elif kind in ("name", "string"):
            # Let the PDF engine resolve an actual named destination. A failed
            # name must not be treated as a printed page number or an offset.
            name = value.lstrip("/") if kind == "name" else value
            resolved = document.resolve_link(name)
            if resolved and isinstance(resolved[0], int) and 0 <= resolved[0] < len(document):
                return resolved[0] + 1
            # Some named destinations are only exposed through the name tree;
            # resolve_link can return (-1, nan, nan) for these valid PDF names.
            named = document.resolve_names().get(name, {})
            target = named.get("page")
            if isinstance(target, int) and 0 <= target < len(document):
                return target + 1
    except Exception:
        return None
    return None


def _title_and_label(lines: list[dict], width: float) -> tuple[str, Optional[str], float]:
    ordered = sorted(lines, key=lambda line: (round(line["bbox"][1], 1), line["bbox"][0]))
    labels = [line for line in ordered if _label(line["text"]) and line["bbox"][0] > width * .65]
    label_line = labels[-1] if len(labels) == 1 else None
    title_lines = [line for line in ordered if line is not label_line]
    title = " ".join(line["text"].strip() for line in title_lines).strip()
    page_label = label_line["text"].strip() if label_line else None
    if not page_label:
        match = re.match(r"^(.*?)(?:\s*" + LEADER + r"|\t+|\s{2,})(\S+)\s*$", title)
        if match and _label(match.group(2)):
            title, page_label = match.group(1).strip(), match.group(2)
    title = re.sub(r"\s*" + LEADER + r"$", "", title).strip()
    title = re.sub(r"\s+", " ", title)
    left = min((line["bbox"][0] for line in title_lines), default=0)
    return title, page_label, left


def _outline_target(document: Any, title: str) -> Optional[int]:
    """Resolve an unlinked printed row only against an unambiguous PDF outline.

    An explicit byline can follow a short outline title, but arbitrary prefix
    matches or printed-page offsets are insufficient destination evidence.
    """
    def key(text):
        return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()
    candidates = {key(title)}
    credit = re.split(r"\s+(?:by|edited by|written by)\s+", title, maxsplit=1, flags=re.I)
    if len(credit) == 2:
        candidates.add(key(credit[0]))
    try:
        targets = {entry[2] for entry in document.get_toc()
                   if len(entry) >= 3 and key(entry[1]) in candidates and 1 <= entry[2] <= len(document)}
    except Exception:
        return None
    return next(iter(targets)) if len(targets) == 1 else None


def _linked_rules(page, links, headings):
    """Accept only thin strokes by linked text and a single title separator."""
    drawings = page.get_drawings()
    if not drawings:
        return False
    heading = fitz.Rect(headings[0]["bbox"]) if len(headings) == 1 else None
    for drawing in drawings:
        rect = fitz.Rect(drawing["rect"])
        items = drawing.get("items")
        if (rect.height > 1.5 or rect.width <= 0 or (drawing.get("width") or 0) > 1.5
                or not items or any(item[0] not in ("l", "re") for item in items)):
            return False
        # A linked title may be underlined in several fragments. Require
        # correspondence to actual text, even for a page-wide annotation.
        if any(link.x0 - 2 <= rect.x0 and rect.x1 <= link.x1 + 2
               and text.x0 - 2 <= rect.x0 and rect.x1 <= text.x1 + 2
               and text.y1 - .35 * text.height <= rect.y0 <= text.y1 + .25 * text.height
               for link, text in links):
            continue
        if (heading is not None and heading.y1 <= rect.y0 <= heading.y1 + heading.height
                and rect.width <= page.rect.width * .8
                and abs((rect.x0 + rect.x1) - (heading.x0 + heading.x1)) <= 6):
            heading = None
            continue
        return False
    return True


def _linked_outline(document, rows):
    """Corroborate split labels and indentation with exact bookmark evidence."""
    try:
        outline = document.get_toc()
    except Exception:
        return rows
    if not outline:
        return rows
    levels = {level for level, _, _ in outline}
    by_page = {}
    for level, title, number in outline:
        by_page.setdefault(number, set()).add((level, " ".join(title.split())))

    result = []
    for row in rows:
        entries = by_page.get(row["target_page"], set())
        previous = result[-1] if result else None
        # Separate annotations often cover a part number and a subtitle.
        # A shared page alone cannot combine two independent entries.
        if (len(entries) == 1 and previous and not previous["page_label"]
                and previous["target_page"] == row["target_page"]
                and 0 < row["top"] - previous["top"] <= 3 * max(row["size"], previous["size"])):
            level, title = next(iter(entries))
            pattern = re.escape(previous["title"]) + r"(\s*[|:–—-]?\s+)" + re.escape(row["title"])
            match = re.fullmatch(pattern, title, re.I)
            if match:
                previous["title"] += match[1] + row["title"]
                previous["page_label"] = row["page_label"]
                previous["level"] = min(6, level - min(levels) + 1)
                previous["confirmed"] = True
                continue
        matches = {level for level, title in entries if title.casefold() == row["title"].casefold()}
        if len(matches) == 1:
            row["confirmed"] = True
            if len(levels) > 1:
                row["level"] = min(6, matches.pop() - min(levels) + 1)
        result.append(row)
    return result


def extract_contents(document: Any, page: Any, lines: list[dict], *, heading_present: bool = False, continuing: bool = False) -> Optional[dict]:
    """Return semantic toc-entry blocks, or a reason for a safe page fallback."""
    heading_lines = [line for line in lines if CONTENTS_HEADING.fullmatch(line["text"].strip())]
    if not (heading_present or heading_lines or continuing):
        return None
    links = [link for link in page.get_links() if link.get("from") and link.get("kind") in (fitz.LINK_GOTO, fitz.LINK_NAMED)]
    # Some editions list their own contents page among the front matter.
    heading_lines = [line for line in heading_lines if not any(
        _area(fitz.Rect(link["from"]) & fitz.Rect(line["bbox"])) >= _area(fitz.Rect(line["bbox"])) * .55
        for link in links)]
    body = [line for line in lines if line not in heading_lines]
    if not body:
        return None
    rows = []
    assigned = set()
    linked_lines = []
    destinations = {}
    for link in links:
        rect = fitz.Rect(link["from"])
        selected = []
        selected_indices = []
        for index, line in enumerate(body):
            line_rect = fitz.Rect(line["bbox"])
            intersection = line_rect & rect
            # A PDF link often covers only the title while the native line
            # includes dot leaders and a far-right folio. Recover that whole
            # evidenced row, rather than dropping its unlinked visible pieces.
            leader_row = (bool(re.search(LEADER + r"\S+\s*$", line["text"]))
                          and intersection.height >= line_rect.height * .55
                          and intersection.width >= min(line_rect.width, rect.width) * .5)
            detached_folio = (_label(line["text"]) and line_rect.x0 > page.rect.width * .65
                              and min(line_rect.y1, rect.y1) - max(line_rect.y0, rect.y0) >= line_rect.height * .55)
            if _area(intersection) >= _area(line_rect) * .55 or leader_row or detached_folio:
                selected.append(line)
                selected_indices.append(index)
        if not selected:
            continue
        target = destination_page(document, link)
        if any(destinations.get(index, target) != target for index in selected_indices):
            return {"fallback": "Overlapping contents links disagree. The original layout is retained in automatic mode."}
        if any(index in assigned for index in selected_indices):
            continue
        title, page_label, left = _title_and_label(selected, page.rect.width)
        if not title or len(title) > 1000:
            continue
        rows.append({"title": title, "page_label": page_label, "target_page": target,
                     "left": left, "top": min(line["bbox"][1] for line in selected), "right": max(line["bbox"][2] for line in selected),
                     "size": selected[0]["size"]})
        if target:
            linked_lines.extend((rect, fitz.Rect(line["bbox"])) for line in selected)
        destinations.update(dict.fromkeys(selected_indices, target))
        assigned.update(selected_indices)
    if links:
        # Publishers sometimes annotate only the main chapters, leaving printed
        # front matter unlinked. Recover complete native rows, not an arbitrary
        # fragment of the remaining page. An unexplained note still triggers
        # the safe fallback below.
        groups = {}
        for index, line in enumerate(body):
            if index not in assigned:
                groups.setdefault(line.get("block", index), []).append(index)
        for indices in groups.values():
            selected = [body[index] for index in indices]
            title, page_label, left = _title_and_label(selected, page.rect.width)
            if not title or len(title) > 1000:
                continue
            target = _outline_target(document, title)
            labels = [line for line in selected if _label(line["text"]) and line["bbox"][0] > page.rect.width * .65]
            complete_row = len(labels) == 1 and len(selected) > 1 and bool(page_label)
            if not complete_row and not (target and len(selected) == 1):
                continue
            rows.append({"title": title, "page_label": page_label, "target_page": target, "left": left,
                         "top": min(line["bbox"][1] for line in selected), "right": max(line["bbox"][2] for line in selected),
                         "size": selected[0]["size"]})
            assigned.update(indices)
    # Unlinked contents can still be made readable, but the target stays absent.
    if not links:
        starts = [i for i, line in enumerate(body) if _label(line["text"]) and line["bbox"][0] > page.rect.width * .65]
        if len(starts) >= 3:
            labels = sorted((body[i] for i in starts), key=lambda line: line["bbox"][1])
            for number, label in enumerate(labels):
                top = label["bbox"][1] - max(2, label["size"] * .35)
                bottom = labels[number + 1]["bbox"][1] - 2 if number + 1 < len(labels) else page.rect.height
                selected_indices = [i for i, line in enumerate(body) if top <= line["bbox"][1] < bottom]
                selected = [body[i] for i in selected_indices]
                title, page_label, left = _title_and_label(selected, page.rect.width)
                if title and page_label:
                    rows.append({"title": title, "page_label": page_label, "target_page": None, "left": left,
                                 "top": top, "right": max(line["bbox"][2] for line in selected), "size": selected[0]["size"]})
                    assigned.update(selected_indices)
        elif not starts:
            # Dot leaders are strong row evidence even when the PDF stores the
            # title and folio in one span. A number alone is not sufficient.
            for index, line in enumerate(body):
                title, page_label, left = _title_and_label([line], page.rect.width)
                if title and page_label:
                    rows.append({"title": title, "page_label": page_label, "target_page": None,
                                 "left": left, "top": line["bbox"][1], "right": line["bbox"][2], "size": line["size"]})
                    assigned.add(index)
    fully_linked = len(linked_lines) == len(body)
    if fully_linked:
        rows.sort(key=lambda row: (row["top"], row["left"]))
        rows = _linked_outline(document, rows)
    if len(rows) < 3 and not (continuing and fully_linked and all(row.get("confirmed") for row in rows)):
        # A continuation heuristic cannot turn an ordinary prose page into TOC.
        return {"fallback": "Contents layout could not be reconstructed confidently."} if heading_present or heading_lines else None
    if len(assigned) != len(body):
        return {"fallback": "Some contents text lies outside the recognized entries; its page layout is preserved to avoid losing it."}
    for row in rows:
        if row["target_page"] is None:
            row["target_page"] = _outline_target(document, row["title"])
    # Separate true two-column contents before determining indentation levels.
    middle = page.rect.width / 2
    two_columns = sum(row["right"] < middle + 5 for row in rows) >= 2 and sum(row["left"] > middle - 5 for row in rows) >= 2
    if two_columns:
        rows.sort(key=lambda row: (row["left"] >= middle, row["top"]))
    else:
        rows.sort(key=lambda row: (row["top"], row["left"]))
    blocks = []
    if heading_lines:
        heading = heading_lines[0]["text"].strip()
        if all(len(part) == 1 for part in heading.split()):
            heading = "".join(heading.split())
        blocks.append({"id": "", "type": "heading", "text": heading, "source_page": page.number + 1, "level": 1,
                       "_top": heading_lines[0]["bbox"][1], "_bottom": heading_lines[0]["bbox"][3]})
    for row in rows:
        peers = [candidate for candidate in rows if not two_columns or (candidate["left"] >= middle) == (row["left"] >= middle)]
        indent = row["left"] - min(candidate["left"] for candidate in peers)
        level = row.get("level") or min(6, 1 + max(0, int(round(indent / max(15, row["size"] * 1.5)))))
        block = {"id": "", "type": "toc-entry", "text": row["title"], "source_page": page.number + 1, "level": level,
                 "_top": row["top"], "_bottom": row["top"], "_left": row["left"]}
        if row["page_label"]:
            block["page_label"] = row["page_label"]
        if row["target_page"]:
            block["target_page"] = row["target_page"]
        blocks.append(block)
    result = {"blocks": blocks, "entries": len(rows), "linked": sum(row["target_page"] is not None for row in rows)}
    if fully_linked and _linked_rules(page, linked_lines, heading_lines):
        result["decorative_rules"] = True
    return result


def extract_index(page: Any, lines: list[dict], *, heading_present: bool, columns=None, dehyphenate=True) -> Optional[list[dict]]:
    """Preserve index entries and their indentation without inventing hyperlinks."""
    if not heading_present or len(lines) < 6:
        return None
    folio = r"(?:\d+(?:n\d+)?|[ivxlcdm]+)(?:[–−-](?:\d+(?:n\d+)?|[ivxlcdm]+))?(?:ff?\.?)?"
    folio_end = re.compile(r"(?:^|[,;]\s*)" + folio + r"(?:\s*[,;]\s*" + folio + r")*[.)]?$", re.I)
    if sum(bool(folio_end.search(line["text"].strip())) for line in lines) < 4:
        return None
    middle = columns[0] if columns else None
    body = [line for line in lines if not re.fullmatch(r"index", line["text"].strip(), re.I)]
    lefts = {}
    rights = {}
    for side in (0, 1):
        members = [line for line in body if int(middle is not None and line["bbox"][0] >= middle) == side]
        if members:
            lefts[side] = min(line["bbox"][0] for line in members)
            rights[side] = max(line["bbox"][2] for line in members)
    blocks = []
    previous = None
    for line in lines:
        text = line["text"].strip()
        side = int(middle is not None and line["bbox"][0] >= middle)
        if re.fullmatch(r"index", text, re.I) or re.fullmatch(r"[A-Z]", text):
            blocks.append({"id": "", "type": "heading", "text": text, "runs": [dict(run) for run in line["runs"]],
                           "source_page": page.number + 1, "level": 1 if text.casefold() == "index" else 2,
                           "_top": line["bbox"][1], "_bottom": line["bbox"][3], "_left": line["bbox"][0], "_size": line["size"]})
            previous = line
            continue
        indent = line["bbox"][0] - lefts.get(side, line["bbox"][0])
        level = min(6, 1 + max(0, int(round(indent / max(14, line["size"] * 1.5)))))
        continuing = False
        if previous and blocks and blocks[-1]["type"] == "index-entry":
            same_side = int(middle is not None and previous["bbox"][0] >= middle) == side
            prior = blocks[-1]["text"]
            near_right = previous["bbox"][2] > rights.get(side, page.rect.width) - line["size"] * 3
            starts_reference = bool(re.match(r"^(?:\d|[(])", text))
            prior_incomplete = not bool(folio_end.search(prior))
            gap = line["bbox"][1] - previous["bbox"][3]
            hanging_indent = line["bbox"][0] - blocks[-1]["_left"] >= line["size"] * 1.3
            continuing = (same_side and indent > line["size"] * .6 and 0 <= gap < line["size"] * 1.1
                          and prior_incomplete and (hanging_indent or near_right or starts_reference or prior.endswith((",", "-", "–"))))
        if continuing:
            old = blocks[-1]
            join_hyphen = dehyphenate and bool(re.search(r"[^\W\d_]\-$", old["text"])) and text[:1].islower()
            if join_hyphen:
                old["text"] = old["text"][:-1]
                old["runs"][-1]["text"] = old["runs"][-1]["text"][:-1]
            else:
                old["text"] += " "
                old["runs"].append({"text": " "})
            old["text"] += text
            old["runs"].extend(dict(run) for run in line["runs"])
            old["_bottom"] = line["bbox"][3]
        else:
            blocks.append({"id": "", "type": "index-entry", "text": text, "runs": [dict(run) for run in line["runs"]],
                           "source_page": page.number + 1, "level": level, "_top": line["bbox"][1],
                           "_bottom": line["bbox"][3], "_left": line["bbox"][0], "_size": line["size"]})
        previous = line
    return blocks
