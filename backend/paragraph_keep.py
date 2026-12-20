"""Conservative eligibility for retaining saved paragraphs in a page comparison."""
from __future__ import annotations

from copy import deepcopy
import re

from pydantic import Field, StrictInt

from backend.models import StrictModel


MAX_ROWS = 32
MAX_CHARS = 1000
_PARAGRAPH_FIELDS = {"id", "type", "text", "source_page", "source_end_page", "runs"}


class Keep(StrictModel):
    page: StrictInt = Field(ge=1, le=1500)
    indices: list[StrictInt] = Field(min_length=1, max_length=MAX_ROWS)


def _limit(left, right):
    return min(8, max(len(left), len(right)) // 10)


def _could_match(left, right):
    """With k edits, at least one of k+1 disjoint pieces must survive intact."""
    limit = _limit(left, right)
    if abs(len(left) - len(right)) > limit:
        return False
    width = len(left) // (limit + 1)
    return any(left[i * width:(i + 1) * width] in right for i in range(limit + 1))


def _close(left, right):
    """Bounded edit distance. Visit at most 17 cells per character."""
    if left == right:
        return True
    limit = _limit(left, right)
    if abs(len(left) - len(right)) > limit:
        return False
    if len(left) == len(right) and sum(a != b for a, b in zip(left, right)) <= limit:
        return True
    previous = {j: j for j in range(limit + 1)}
    for i, char in enumerate(left, 1):
        row = {0: i} if i <= limit else {}
        for j in range(max(1, i - limit), min(len(right), i + limit) + 1):
            cost = min(previous.get(j, limit) + 1,
                       row.get(j - 1, limit) + 1,
                       previous.get(j - 1, limit + 1) + (char != right[j - 1]))
            if cost <= limit:
                row[j] = cost
        if not row:
            return False
        previous = row
    return len(right) in previous


def _plain(block, page):
    if (block["type"] != "paragraph" or block.keys() - _PARAGRAPH_FIELDS
            or block["source_page"] != page or block.get("source_end_page", page) != page):
        return False
    text = block["text"]
    if not 20 <= len(text) <= MAX_CHARS:
        return False
    runs = block.get("runs", [])
    if not runs:
        return True
    return (len(runs) <= 128 and not any(r.get("note_id") for r in runs)
            and sum(len(r["text"]) for r in runs) == len(text)
            and "".join(r["text"] for r in runs) == text)


def _trigrams(text):
    # Ignore numbers and punctuation so repeated labels with different page
    # numbers cannot prove which of two paragraphs a correction belongs to.
    words = re.sub(r"[\W\d_]+", " ", text.casefold()).strip()
    return {words[i:i + 3] for i in range(len(words) - 2)}


def _warning_free(book, group, page):
    # Applying part of a page would otherwise replace the saved OCR reminders
    # with warnings about different text. Other pages keep their own warnings.
    if group["warnings"]:
        return False
    recognized = set()
    for warning in book["warnings"]:
        pages = warning["pages"]
        if page in pages:
            return False
        if warning["code"] == "ocr_review":
            if not pages:
                return False
            recognized.update(pages)
    return len(recognized) == book["stats"].get("ocr_pages")


def eligible(book, group, saved):
    """Offer a subset only when every position has a clear counterpart."""
    replacement = group["replacement"]
    if (not book.get("source_spans") or group["reconstructed"] or group["uncertain_pages"]
            or len(group["pages"]) != 1 or not 2 <= len(saved) == len(replacement) <= MAX_ROWS):
        return []
    page = group["pages"][0]
    if not _warning_free(book, group, page):
        return []
    changed = []
    earlier = []
    # Repetitive pages can have many plausible pairings. Stop offering a
    # partial choice rather than comparing all of them by edit distance.
    budget = 2 * MAX_ROWS * MAX_CHARS
    for index, (before, after) in enumerate(zip(saved, replacement)):
        if (not _plain(before, page) or not _plain(after, page)
                or before.get("source_end_page") != after.get("source_end_page")
                or not _close(before["text"], after["text"])):
            return []
        # Check both versions against both versions of every earlier row.
        # Even an unchanged paragraph could be mistaken for a changed neighbor.
        current = [(t, _trigrams(t)) for t in dict.fromkeys((before["text"], after["text"]))]
        for text, grams in current:
            if len(grams) < 10:
                return []
            for other, fragments in earlier:
                if 10 * len(grams & fragments) >= 7 * min(len(grams), len(fragments)):
                    return []
                if _could_match(text, other):
                    budget -= max(len(text), len(other))
                    if budget < 0 or _close(text, other):
                        return []
        earlier.extend(current)
        if before["text"] != after["text"] or before.get("runs") != after.get("runs"):
            changed.append(index)
    return changed if len(changed) >= 2 else []


def retain(book, selected, choices):
    """Recompute eligibility from the saved book and the claimed proposal."""
    remaining = {group["pages"][0]: group for group in selected}
    updates = []
    for choice in choices:
        group = remaining.pop(choice.page, None)
        if not group or len(set(choice.indices)) != len(choice.indices):
            raise ValueError("Choose each saved paragraph once on a selected page.")
        saved = [b for b in book["chapters"][group["chapter"]]["blocks"] if b["source_page"] == choice.page]
        allowed = set(eligible(book, group, saved))
        if not set(choice.indices) < allowed:
            raise ValueError("Keep only eligible saved paragraphs and leave at least one change to apply.")
        updates.extend((group["replacement"], i, saved[i]) for i in choice.indices)
    for replacement, index, block in updates:
        replacement[index] = deepcopy(block)
