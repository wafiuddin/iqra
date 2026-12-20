"""Punctuation decisions at a confirmed line wrap. No PDF or OCR layout decisions."""
from __future__ import annotations

import re

_PART = r"[^\W\d_]{1,60}"
_PRINTED = re.compile(rf"(?<![\w-]){_PART}(?:-{_PART}){{1,5}}(?![\w-])")
_SIDE = rf"{_PART}(?:-{_PART}){{0,4}}"
_LEFT = re.compile(rf"(?<![\w-])({_SIDE})-$")
_RIGHT = re.compile(rf"({_SIDE})(?![\w-])")


def printed_compounds(pages, *, multipart=False):
    """Collect complete native spellings with one unambiguous hyphen pattern."""
    def rows(hyphen_only=False):
        for page in pages:
            if not page["ocr"]:
                for row in page["lines"]:
                    if not row.get("_ocr") and (not hyphen_only or "-" in row["text"]):
                        yield row["text"].casefold()

    # Group spellings by letters. A solid spelling or differently placed
    # hyphens leave no unique evidence for preserving the printed break.
    spellings = {}
    for value in rows(hyphen_only=True):
        for word in _PRINTED.findall(value):
            if not multipart and word.count("-") > 1:
                continue
            solid = word.replace("-", "")
            if spellings.setdefault(solid, word) != word:
                spellings[solid] = None
    if not spellings:
        return set()
    for value in rows():
        for word in re.findall(r"\b[^\W\d_]+\b", value):
            spellings.pop(word, None)
        if not spellings:
            return set()
    # Each pair accounts for the entire token, e.g. "state-of" + "the-art".
    # Never infer the isolated pair "of" + "the" from that spelling.
    return {(word[:i], word[i + 1:]) for word in spellings.values() if word
            for i, char in enumerate(word) if char == "-"}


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
        if (len(pair[0]) >= 3 and "-" not in pair[0] and pair[0] == pair[1]) or pair in compounds:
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
