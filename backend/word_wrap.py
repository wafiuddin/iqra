"""Punctuation decisions at a confirmed line wrap. No PDF or OCR layout decisions."""
from __future__ import annotations

import re

_TOKEN = r"[^\W\d_]"
_PRINTED = re.compile(rf"(?<![\w-])({_TOKEN}{{1,60}})-({_TOKEN}{{1,60}})(?![\w-])")
_LEFT = re.compile(rf"\b({_TOKEN}{{1,60}})-$")
_RIGHT = re.compile(rf"({_TOKEN}{{1,60}})\b")


def printed_compounds(pages):
    """Only trust an exact unbroken native spelling without a competing solid form."""
    def rows(hyphen_only=False):
        for page in pages:
            if not page["ocr"]:
                for row in page["lines"]:
                    if not hyphen_only or "-" in row["text"]:
                        yield row["text"].casefold()

    candidates = set()
    for value in rows(hyphen_only=True):
        candidates.update(_PRINTED.findall(value))
    if not candidates:
        return candidates
    joined = {a + b for a, b in candidates}
    for value in rows():
        joined.difference_update(re.findall(r"\b[^\W\d_]+\b", value))
        if not joined:
            return set()
    return {(a, b) for a, b in candidates if a + b in joined}


def year_continuation(previous, following):
    """Allow only an ascending four-digit pair at an otherwise valid page edge."""
    start = re.search(r"\b([12][0-9]{3})[-–]$", previous)
    end = re.match(r"([12][0-9]{3})\b", following)
    return bool(start and end and start[1] < end[1])


def _separator(previous, following, dehyphenate, soft, compounds):
    if previous.endswith(" "):
        return ""
    if not previous or not following:
        return " "
    if previous[-1] in "-–" and previous[-2:-1].isdigit() and following[0].isdigit():
        return ""
    if previous.endswith("\u2011") and previous[-2:-1].isalnum() and following[0].isalnum():
        return ""
    if previous.endswith(".") and re.search(r"\bhttps?://[\w.-]+\.$", previous, re.I) and re.match(r"[a-z]{2,20}/\S", following, re.I):
        return ""
    if soft and dehyphenate and previous[-1].isalpha() and following[0].isalpha():
        return ""
    if not previous.endswith("-") or not following[0].isalnum():
        return " "
    if re.search(r"\b(?:https?://|www\.)\S+-$", previous, re.I):
        return ""
    if not dehyphenate or not previous[-2:-1].isalpha():
        return " "
    left, right = _LEFT.search(previous), _RIGHT.match(following)
    if left and right:
        pair = (left[1].casefold(), right[1].casefold())
        if (len(pair[0]) >= 3 and pair[0] == pair[1]) or pair in compounds:
            return ""
    # None consumes an ordinary optional print hyphen.
    return None if following[0].islower() else " "


def join_runs(left, right, dehyphenate, *, soft=False, compounds=()):
    if not left or not right:
        return [dict(r) for r in (left or right)]
    result = [dict(r) for r in left]
    separator = _separator("".join(r["text"] for r in result), "".join(r["text"] for r in right),
                           dehyphenate, soft, compounds)
    if separator is None:
        result[-1]["text"] = result[-1]["text"][:-1]
        if not result[-1]["text"]:
            result.pop()
    elif separator:
        result.append({"text": separator, "bold": False, "italic": False})
    result.extend(dict(r) for r in right)
    merged = []
    for run in result:
        if merged and all(merged[-1].get(key, False) == run.get(key, False)
                          for key in ("bold", "italic", "superscript", "note_id")):
            merged[-1]["text"] += run["text"]
        else:
            merged.append(run)
    return merged
