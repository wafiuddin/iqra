"""Conservative evidence for horizontal prose columns."""
import re
from statistics import median
import unicodedata


_CAPTION = re.compile(r"^(?:table|tabel|jadual|fig(?:ure|\.)?|gambar|rajah)\s+(?:\d+[a-z]?|[ivxlcdm]+)\b", re.I)


def _native_prose(lines):
    return not any(
        row.get("_ocr") or row.get("_logical") is not None
        or abs(row["dir"][1]) > .01 or row["dir"][0] < .99
        or any(unicodedata.bidirectional(c) in ("R", "AL") for c in row["text"])
        for row in lines
    )


def uneven_columns(lines, width, body):
    """Locate a real gutter when the normal centered-page test is inconclusive."""
    if len(lines) < 10 or not _native_prose(lines):
        return None
    # Use several lines of ordinary prose as evidence on *each* side. A
    # sequence of dates, amounts or short labels is not a second article.
    candidates = sorted((row["bbox"] for row in lines
                         if .9 * body <= row["size"] <= 1.1 * body
                         and len(row["text"].split()) >= 4
                         and sum(c.isalpha() for c in row["text"]) >= 18
                         and row["bbox"][2] - row["bbox"][0] >= width * .21))
    if len(candidates) < 10:
        return None
    # A full-width body line would bridge any apparent gap and veto this path.
    origins = [box[0] for box in candidates]
    gap, start = max((right - left, i) for i, (left, right) in enumerate(zip(origins, origins[1:]), 1))
    if gap < width * .2 or min(start, len(candidates) - start) < 5:
        return None
    left, right = candidates[:start], candidates[start:]
    x1 = max(box[2] for box in left)
    x2 = right[0][0]
    if x2 - x1 < max(body * 1.5, width * .025):
        return None
    middle = (x1 + x2) / 2
    if not .26 * width < middle < .74 * width:
        return None
    top = max(min(b[1] for b in lane) for lane in (left, right))
    bottom = min(max(b[3] for b in lane) for lane in (left, right))
    if bottom - top < max(50, body * 5):
        return None
    for lane in (left, right):
        margin = median(b[0] for b in lane)
        if sum(top <= b[1] < bottom and abs(b[0] - margin) < body for b in lane) < 4:
            return None
    return middle, top


def _clear_section(rows, middle, body, start, end):
    """Require a clear gutter with no third margin or stray crossing line."""
    for right in (False, True):
        lane = [row for row in rows if (row["bbox"][0] >= middle) == right]
        if not lane:
            return False
        origin = median(row["bbox"][0] for row in lane)
        # A wide gutter can contain the end of a local heading. Require
        # the divider to extend into the printed text on both sides.
        if right and end < origin + body:
            return False
        if not right and start > max(r["bbox"][2] for r in lane) - body:
            return False
        for row in lane:
            x0, _, x1, _ = row["bbox"]
            if (x0 < middle < x1 or abs(x0 - origin) > 2 * body
                    or row["size"] < body * .85):
                return False
    return True


def ruled_columns(lines, width, body, drawings):
    """Recognize one thin stroke in the gutter or below a shared headline."""
    if not drawings or not 10 <= len(lines) <= 350:
        return None
    layout = uneven_columns(lines, width, body)
    if not layout:
        return None
    # Two likely articles with unexplained marks cannot safely fall back to
    # reading across each baseline. Preserve them unless the whole rule fits.
    if len(drawings) != 1:
        return ()
    rule, = drawings
    if (rule["type"] != "s" or rule["closePath"] or len(rule["items"]) != 1
            or rule["items"][0][0] != "l" or rule["dashes"] != "[] 0"
            or not 0 <= rule["width"] <= min(1.5, body * .15)):
        return ()
    rows = sorted(lines, key=lambda row: (row["bbox"][1], row["bbox"][0]))
    middle, _ = layout
    headline = rows[0] if rows[0]["size"] >= 1.24 * body else None
    prose = rows[1:] if headline else rows
    start, end = (headline["bbox"][0], headline["bbox"][2]) if headline else (0, width)
    if (not _clear_section(prose, middle, body, start, end)
            or any(_CAPTION.match(row["text"]) for row in rows)
            or any(run.get("superscript") for row in rows for run in row["runs"])
            or any(row["size"] > body * 1.15 or len(row["text"].split()) < 3
                   or sum(c.isalpha() for c in row["text"]) < 10 for row in prose)):
        return ()

    top = min(row["bbox"][1] for row in prose)
    bottom = max(row["bbox"][3] for row in prose)
    title_end = headline["bbox"][3] if headline else 0
    if title_end + body > top:
        return ()
    x0, y0, x1, y1 = rule["rect"]
    if x0 == x1:
        left = max(r["bbox"][2] for r in prose if r["bbox"][0] < middle)
        right = min(r["bbox"][0] for r in prose if r["bbox"][0] >= middle)
        if (not left + .5 * body <= x0 <= right - .5 * body or y0 < title_end + .5 * body
                or abs(y0 - top) > 3 * body or abs(y1 - bottom) > 3 * body):
            return ()
    elif y0 == y1 and headline:
        left = min(r["bbox"][0] for r in prose)
        right = max(r["bbox"][2] for r in prose)
        if (not title_end + .5 * body <= y0 <= top - .5 * body
                or x0 > left + 3 * body or x1 < right - 3 * body):
            return ()
    else:
        return ()
    return ((rows, layout),)


def divided_sections(lines, width, body):
    """Return two measured regions, () for uncertain sections, or None for ordinary pages."""
    def headline(row):
        x0, _, x1, _ = row["bbox"]
        return (row["size"] >= 1.24 * body and x1 - x0 >= .45 * width
                and x0 < .4 * width and x1 > .6 * width)

    if not 17 <= len(lines) <= 350 or not any(map(headline, lines)):
        return None
    rows = sorted(lines, key=lambda row: (row["bbox"][1], row["bbox"][0]))
    # Leave the opening title out of the candidate set. A second divider
    # inside either region will fail the clear-gutter check below.
    index = next((i for i in range(8, len(rows) - 8) if headline(rows[i])), None)
    if index is None:
        return None
    before, after = rows[:index], rows[index:]
    upper = uneven_columns(before, width, body)
    lower = uneven_columns(after, width, body)
    x0, y0, x1, y1 = after[0]["bbox"]
    crossed = [layout for layout in (upper, lower)
               if layout and x0 + 2 * body < layout[0] < x1 - 2 * body]
    if not crossed:
        return None
    # An apparent divider with only one trustworthy pair cannot establish
    # the reading order of the whole sheet, especially if the margins change.
    if (len(crossed) != 2
            or y0 - max(row["bbox"][3] for row in before) < body
            or after[1]["bbox"][1] - y1 < body
            or len(after[0]["text"].split()) > 20 or len(after[0]["text"]) >= 160
            or any(run.get("superscript") for row in rows for run in row.get("runs", ()))):
        return ()
    start = 0
    if headline(before[0]) and before[0]["bbox"][0] < upper[0] < before[0]["bbox"][2]:
        if before[1]["bbox"][1] - before[0]["bbox"][3] < body:
            return ()
        start = 1
    if (not _clear_section(before[start:], upper[0], body, x0, x1)
            or not _clear_section(after[1:], lower[0], body, x0, x1)):
        return ()
    return ((before, upper), (after, lower))


def framed_columns(lines, width, body):
    """Test whether wide prose sits entirely outside a single pair of articles."""
    if not 11 <= len(lines) <= 350:
        return None
    wide, narrow = [], []
    for row in lines:
        x0, _, x1, _ = row["bbox"]
        (wide if x1 - x0 >= width * .55 else narrow).append(row)
    if not any(.9 * body <= row["size"] <= 1.1 * body for row in wide):
        return None
    # Exclude potential leads and conclusions only to test the hypothesis.
    # Each column still needs independent margins and substantial overlap.
    layout = uneven_columns(narrow, width, body)
    if not layout or not _native_prose(wide):
        return None
    middle, _ = layout
    if not all(row["bbox"][0] < middle < row["bbox"][2] for row in wide):
        return None
    top = min(row["bbox"][1] for row in narrow)
    bottom = max(row["bbox"][3] for row in narrow)
    for row in wide:
        _, start, _, end = row["bbox"]
        # A bridge inside either article remains ambiguous, even if its
        # vertical position falls outside the overlap of the two articles.
        if not (end + body <= top or start >= bottom + body):
            return ()
        if not (.9 * body <= row["size"] <= 1.1 * body
                or (end < top and row["size"] >= 1.24 * body)):
            return ()
    # The shortest horizontal span must still reach both columns. Use
    # the innermost ends of all wide rows, including a possible title.
    left = max(row["bbox"][0] for row in wide)
    right = min(row["bbox"][2] for row in wide)
    if (not _clear_section(narrow, middle, body, left, right)
            or any(run.get("superscript") for row in lines for run in row.get("runs", ()))):
        return ()
    rows = sorted(lines, key=lambda row: (row["bbox"][1], row["bbox"][0]))
    return ((rows, layout),)


def three_columns(lines, width, body):
    """Resolve three simultaneous columns before accepting a two-column guess.

    Return None without evidence of a third article. An empty tuple signals
    three competing margins with insufficient evidence to reflow safely.
    """
    if not 13 <= len(lines) <= 350:
        return None
    display = [row for row in lines if row["size"] >= 1.24 * body]
    groups = []
    prose = sorted((row for row in lines if row["size"] < 1.24 * body), key=lambda row: row["bbox"][0])
    for row in prose:
        if not groups or row["bbox"][0] - groups[-1][-1]["bbox"][0] > max(.1 * width, 5 * body):
            groups.append([])
        groups[-1].append(row)
    lanes = [group for group in groups if len(group) >= 3]
    if len(lanes) < 3:
        return None
    # Separate sections can move their two margins halfway down the sheet.
    # They do not form a third column unless all three run side by side.
    top = max(min(row["bbox"][1] for row in lane) for lane in lanes)
    bottom = min(max(row["bbox"][3] for row in lane) for lane in lanes)
    if bottom <= top:
        return None
    counts = []
    for lane in lanes:
        origin = median(row["bbox"][0] for row in lane)
        counts.append(sum(abs(row["bbox"][0] - origin) < body and .9 * body <= row["size"] <= 1.1 * body
                          and len(row["text"].split()) >= 4 and sum(c.isalpha() for c in row["text"]) >= 14
                          and row["bbox"][2] - row["bbox"][0] >= width * .13 for row in lane))
    if sum(count >= 5 for count in counts) < 2:
        return None
    if (len(groups) != 3 or min(counts) < 5 or bottom - top < max(50, 5 * body)
            or not _native_prose(lines) or len(display) > 1
            or any(run.get("superscript") for row in lines for run in row.get("runs", ()))):
        return ()
    for lane in lanes:
        origin = median(row["bbox"][0] for row in lane)
        if (sum(top <= row["bbox"][1] < bottom for row in lane) < 4
                or any(abs(row["bbox"][0] - origin) > 2 * body or row["size"] < .85 * body for row in lane)):
            return ()
        lane.sort(key=lambda row: row["bbox"][1])
    for left, right in zip(lanes, lanes[1:]):
        if min(r["bbox"][0] for r in right) - max(r["bbox"][2] for r in left) < max(.02 * width, body * 1.25):
            return ()
    if display:
        x0, _, x1, y1 = display[0]["bbox"]
        if (y1 + body > min(r["bbox"][1] for r in prose)
                or x0 + body > max(r["bbox"][2] for r in lanes[0])
                or x1 - body < min(r["bbox"][0] for r in lanes[-1])):
            return ()
        lanes[0].insert(0, display[0])
    # Each region is already a single column. Never use a second page-wide
    # split or join the bottom of one article to the top of the next.
    return tuple((lane, None) for lane in lanes)
