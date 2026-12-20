"""Conservative evidence for two unequal columns of horizontal prose."""
from statistics import median
import unicodedata


def uneven_columns(lines, width, body):
    """Locate a real gutter when the normal centered-page test is inconclusive."""
    if len(lines) < 10 or any(
        row.get("_ocr") or row.get("_logical") is not None
        or abs(row["dir"][1]) > .01 or row["dir"][0] < .99
        or any(unicodedata.bidirectional(c) in ("R", "AL") for c in row["text"])
        for row in lines
    ):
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
