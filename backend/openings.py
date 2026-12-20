"""Recover display initials and wrapped labels without altering ordinary prose."""
from __future__ import annotations

import re

from .structured_text import REFERENCE_CUE


def _bold(row):
    return sum(len(run["text"]) for run in row["runs"] if run.get("bold")) >= len(row["text"]) * .9


def _centered(row, width):
    left, _, right, _ = row["bbox"]
    return abs((left + right - width) / 2) <= row["size"] * .3 and right - left <= width * .68


def _combine(rows, separator=" "):
    """Turn wrapped display type into one row while retaining all emphasis."""
    runs = []
    for row in rows:
        if runs:
            runs.append({**runs[-1], "text": separator})
        runs.extend(row["runs"])
    boxes = [row["bbox"] for row in rows]
    return dict(rows[0], runs=runs, text="".join(r["text"] for r in runs),
                bbox=(min(b[0] for b in boxes), boxes[0][1], max(b[2] for b in boxes), boxes[-1][3]))


def _part_heading(pair, width, size, outline):
    if len(pair) != 2:
        return pair
    label, title = pair
    if (not re.fullmatch(r"(?:part|book|chapter|volume)\s+(?:\d+|[ivxlcdm]+)", label["text"], re.I)
            or not all(_bold(r) and _centered(r, width) and r["size"] >= size * 1.25 for r in pair)
            or not 0 < title["bbox"][1] - label["bbox"][3] <= size * 2.5):
        return pair
    # Preserve explicit bookmark punctuation only for an exact title match.
    matched = re.fullmatch(re.escape(label["text"]) + r"(\s*[|:–—.-]?\s*)" + re.escape(title["text"]),
                           outline or "", re.I)
    return [_combine(pair, matched[1] if matched and matched[1] else " ")]


def _initial_space(letter, lead, rest):
    """A decorated first-person pronoun or article may be a whole word."""
    if letter not in {"I", "A"}:
        return ""
    first = lead["text"].split()[0]
    if len(first) < 2 or not first.isalpha():
        return ""
    # Trust a repeated phrase or an independently attested complete word.
    other = " ".join(row["text"] for row in rest)
    if re.search(r"\b" + letter + " " + re.escape(first) + r"\b", other):
        return " "
    if (len(first) >= 3 and re.search(r"\b" + re.escape(first) + r"\b", other)
            and not re.search(r"\b" + re.escape(letter + first) + r"\b", other, re.I)):
        return " "
    return ""


def _drop_cap(rows, width, size, outline):
    """Recognize one tall initial immediately left of the first prose line."""
    for i, cap in enumerate(rows[:4]):
        if (i + 2 >= len(rows) or not re.fullmatch(r"[A-Z]", cap["text"])
                or not 1.7 * size <= cap["size"] <= 5 * size):
            continue
        above = rows[:i]
        lead, following = rows[i + 1:i + 3]
        left, top, right, bottom = cap["bbox"]
        x0, y0, x1, y1 = lead["bbox"]
        if (not lead["text"][:1].islower() or len(lead["text"].split()) < 2
                or not .85 * size <= lead["size"] <= 1.12 * size
                or left > width * .3 or x1 - x0 < size * 4
                or not -.25 * size <= x0 - right <= size * .65
                or not -.25 * size <= y0 - top <= size * 1.5 or bottom < y1 - size * .25):
            continue
        # An adjacent letter in a table, list or formula is insufficient.
        # Require either a preceding display title or a second wrapped row.
        if above:
            if not all(r["size"] >= size * 1.18 and r["bbox"][3] < top for r in above):
                continue
        elif (abs(following["bbox"][0] - x0) > size * .3 or following["bbox"][1] >= bottom
              or len(following["text"].split()) < 3):
            continue
        body = rows[i + 1:]
        # Undo the temporary inset of the rows wrapping the initial. Keep
        # any additional first-line indent belonging to a new paragraph.
        for j, row in enumerate(body):
            x, y, end, base = row["bbox"]
            if y >= bottom or x < x0 - size * .3 or not .85 * size <= row["size"] <= 1.12 * size:
                break
            body[j] = dict(row, bbox=(x - x0 + left, y, end, base))
        space = _initial_space(cap["text"], lead, body[1:])
        runs = [dict(cap["runs"][0], text=cap["text"] + space), *lead["runs"]]
        body[0] = dict(body[0], text=cap["text"] + space + lead["text"], runs=runs)
        return _part_heading(above, width, size, outline) + body
    return rows


def _subheads(rows, width, size):
    """Use the open space around a compact centered bold label as evidence."""
    def candidate(row):
        return .88 * size <= row["size"] <= 1.1 * size and _centered(row, width) and _bold(row)

    result = []
    i = 0
    while i < len(rows):
        if not candidate(rows[i]) or (i and rows[i]["bbox"][1] - rows[i - 1]["bbox"][3] < size):
            result.append(rows[i])
            i += 1
            continue
        end = i + 1
        while (end < len(rows) and candidate(rows[end])
               and -.2 * size < rows[end]["bbox"][1] - rows[end - 1]["bbox"][3] < .55 * size):
            end += 1
        label = rows[i:end]
        if (len(label) <= 3 and end < len(rows)
                and rows[end]["bbox"][1] - label[-1]["bbox"][3] >= size * .75
                and not _bold(rows[end])
                and any(len(row["text"]) >= 25 for row in rows[end:end + 2])
                and rows[end]["bbox"][0] <= width * .25
                and sum(len(row["text"]) for row in label) <= 150):
            result.append(dict(_combine(label), _opening_subhead=True))
        else:
            result.extend(label)
        i = end
    return result


def repair_opening(lines, width, body_size, outline=None):
    """Resolve opening typography before verse detection and paragraph layout."""
    if len(lines) < 3 or any(row.get("_ocr") or row.get("_logical")
                             or row.get("dir", (1, 0))[0] < .99 for row in lines):
        return lines
    rows = sorted(lines, key=lambda row: (row["bbox"][1], row["bbox"][0]))
    result = _subheads(_drop_cap(rows, width, body_size, outline), width, body_size)
    if len(result) == len(rows) and all(r is prev for r, prev in zip(result, rows)):
        return lines
    return result


_NOTES = re.compile(r"(?:end\s*notes?|notes?(?:\s+and\s+references)?|(?:selected\s+)?references|bibliography)", re.I)
_MARKER = re.compile(r"^([1-9]\d{0,3})[.)]\s+")
_OPEN_URL = re.compile(r"(?:https?://|www\.)\S*[-/?&_=%#]$", re.I)


def _compact_references(rows, body_size):
    """Require consecutive markers and an aligned hanging indent throughout."""
    if len(rows) < 5:
        return []
    left = rows[0]["bbox"][0]
    size = rows[0]["size"]
    if not .5 * body_size <= size < .85 * body_size:
        return []
    groups = []
    previous = indent = number = None
    for row in rows:
        x0, y0, _, y1 = row["bbox"]
        if (abs(row["size"] - size) > .12 * size
                or previous is not None and not -.35 * size < y0 - previous < 1.5 * size):
            return []
        previous = y1
        marker = _MARKER.match(row["text"])
        if marker and abs(x0 - left) < size * .25:
            value = int(marker[1])
            if number is not None and value != number + 1:
                return []
            number = value
            groups.append([row])
        elif groups and .6 * size < x0 - left < size * 4 and not marker:
            if indent is not None and abs(x0 - indent) > size * .25:
                return []
            indent = x0
            groups[-1].append(row)
        else:
            return []
    if (len(groups) < 3 or sum(len(group) > 1 for group in groups) < 2
            or sum(any(REFERENCE_CUE.search(row["text"]) for row in group) for group in groups) < 2):
        return []
    return groups


def _citation_runs(row):
    # Some publishers insert a soft break even inside a continuous URL.
    # Only close it when the next token still contains a path separator.
    return [{**run, "text": re.sub(r"(https?://\S+/)\s+(?=[\w.-]+/\S+)", r"\1", run["text"])}
            for run in row["runs"]]


def repair_references(blocks, ordered_lines, body_size, settings):
    """Separate numbered, small-print citations that run across PDF text blocks."""
    if (not blocks or not ordered_lines or blocks[0]["type"] != "heading"
            or not _NOTES.fullmatch(blocks[0]["text"]) or ordered_lines[0]["text"] != blocks[0]["text"]
            or any(b["type"] != "paragraph" for b in blocks[1:])):
        return blocks
    groups = _compact_references(ordered_lines[1:], body_size)
    if not groups:
        return blocks
    from .extract import _continued_runs
    result = [blocks[0]]
    for group in groups:
        runs = _citation_runs(group[0])
        for previous, line in zip(group, group[1:]):
            # A URL hyphen belongs to its address, even with dehyphenation
            # enabled. Query parameters and paths must not gain spaces.
            if _OPEN_URL.search("".join(r["text"] for r in runs)) and re.match(r"[\w%#/?]", line["text"]):
                runs = runs + _citation_runs(line)
            else:
                runs = _continued_runs(runs, _citation_runs(line), settings, previous)
        result.append({"id": "", "type": "paragraph", "text": "".join(run["text"] for run in runs),
                       "runs": runs, "source_page": blocks[0]["source_page"], "_structured": True,
                       "_reference_row": True, "_top": group[0]["bbox"][1], "_bottom": group[-1]["bbox"][3],
                       "_left": group[0]["bbox"][0], "_size": group[0]["size"]})
    return result


def join_split_subheads(chapters, pages, body_size):
    """Reattach wrapped headings when one line falls past a page break."""
    from .extract import _join_runs
    by_page = {page["number"]: page for page in pages}

    def matches(block, page):
        return (not page.get("ocr") and not page.get("page_image")
                and any(line["text"] == block["text"] and _centered(line, page["width"])
                        and .88 * body_size <= line["size"] <= 1.1 * body_size and _bold(line)
                        for line in page["lines"]))

    for chapter in chapters:
        before = chapter["blocks"]
        after = []
        for current in before:
            previous = after[-1] if after else None
            n = current["source_page"]
            if (previous and current["type"] == "heading" and current.get("level") == 2
                    and previous["type"] == "paragraph" and not previous.get("_structured")
                    and previous["source_page"] == n - 1 and not previous.get("source_end_page")
                    and previous.get("_bottom", 0) > by_page[n - 1]["height"] * .8
                    and current.get("_top", float("inf")) < by_page[n]["height"] * .15
                    and len(current["text"].split()) <= 6 and len(previous["text"].split()) >= 3
                    and re.search(r"\b(?:a|an|the|of|for|to|on|and|or|with|by|our|your|their|my|its)$",
                                  previous["text"], re.I)
                    and matches(previous, by_page[n - 1]) and matches(current, by_page[n])):
                runs = _join_runs(previous["runs"], current["runs"], False)
                previous.update(type="heading", level=2, text="".join(r["text"] for r in runs),
                                runs=runs, source_end_page=n)
            else:
                after.append(current)
        chapter["blocks"] = after
