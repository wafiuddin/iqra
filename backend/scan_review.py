"""Check questionable fragments against the printed line of a recovered scan."""
from __future__ import annotations

import re
from collections import defaultdict

import pymupdf as fitz
from PIL import Image, ImageFilter

# English-only recovery is gated by scan_language. Limit the work to likely
# prose rather than ordinals, formulas, headings, citations or list markers.
_INTRUSION = re.compile(
    r"(?<!\S)(?:[b-hj-z]|[}|]|1(?!(?:st|kg|mm|cm|km|mg|ml|hr|min|m|g|h|s)\b)[a-z]{1,8})(?=\s+[A-Za-z])"
    r"|\b[A-Za-z]+(?:[1|}][a-z]+|1(?=-[A-Z])|}\]|\|(?=\s|$))"
)
_WORD = re.compile(r"\b[A-Za-z]+\b")


def suspicious_prose(lines):
    """Surface unresolved intrusions, even when the optional line retry failed."""
    return any(_INTRUSION.search(row["text"]) and len(row["text"].split()) >= 4
               and not row.get("_scan_margin") for row in lines)


def _read_line(page, row, dpi, tessdata, thin=False):
    clip = (fitz.Rect(row["bbox"]) + (-3, -2, 3, 2)) & page.rect
    if clip.is_empty or clip.width > 750 or clip.height > 55 or page.rotation:
        return ""
    pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=fitz.csRGB)
    if thin:
        # Restore faint white gaps that disappear between heavy ink strokes.
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        image = image.convert("L").filter(ImageFilter.MaxFilter(3)).convert("RGB")
        pix = fitz.Pixmap(fitz.csRGB, pix.width, pix.height, image.tobytes(), False)
        pix.set_dpi(dpi, dpi)
    data = pix.pdfocr_tobytes(language="eng", tessdata=str(tessdata))
    with fitz.open("pdf", data) as result:
        return " ".join(result[0].get_text().split())


def _split_candidates(original):
    """Keep the actual spaces and neighboring words from the older layer."""
    tokens = list(_WORD.finditer(original))
    options = defaultdict(set)
    for i in range(len(tokens)):
        for end in range(i + 1, min(i + 3, len(tokens))):
            if not original[tokens[end - 1].end():tokens[end].start()].isspace():
                break
            parts = tuple(t[0] for t in tokens[i:end + 1])
            if any(len(t) == 1 and t not in ("a", "A", "I") for t in parts):
                continue
            before = tokens[i - 1][0] if i else None
            after = tokens[end + 1][0] if end + 1 < len(tokens) else None
            options["".join(parts)].add((before, parts, after))
    for token in tokens:
        options.pop(token[0], None)
    return options


def _alternatives(text, options):
    tokens = list(_WORD.finditer(text))
    for i, token in enumerate(tokens):
        if token[0] not in options:
            continue
        # A single matching word must be on the same side as in the source.
        values = {" ".join(parts) for before, parts, after in options[token[0]]
                  if (i and tokens[i - 1][0] == before)
                  or (i + 1 < len(tokens) and tokens[i + 1][0] == after)}
        if len(values) == 1:
            yield token, values.pop()


def _anchored(text, match, reads):
    """Require two matching reads and both adjacent words. Keep brackets."""
    if match.start() and text[match.start() - 1] == "[":
        return None
    before = _WORD.findall(text[:match.start()])
    after = _WORD.findall(text[match.end():])
    if not before or not after:
        return None
    context = re.compile(r"\b" + before[-1] + r"\b\W+([a-zA-Z]{1,12})\W+" + after[0] + r"\b")
    values = [context.findall(read) for read in reads]
    votes = [v[0] for v in values if len(v) == 1]
    if len(votes) < 2 or len(set(votes)) > 1:
        return None
    value = votes[0]
    if len(value) != len(match[0]):
        return None
    if len(value) == 1:
        return value if value in {"I", "a"} else None
    # A bad stroke cannot justify rewriting the surrounding letters.
    if all(not a.isalpha() or a == b for a, b in zip(match[0], value)):
        return value
    return None


def review_rows(page, rows, original, tessdata):
    """Verify the few suspect rows after the full-page reading has succeeded."""
    options = _split_candidates(original)
    checked = 0
    result = list(rows)
    for i, row in enumerate(rows):
        text = row["text"]
        if len(text.split()) < 4 or checked >= 4:
            continue
        marks = list(_INTRUSION.finditer(text))
        splits = [(word, value) for word, value in _alternatives(text, options)
                  if not any(m.start() < word.end() and word.start() < m.end() for m in marks)]
        if not marks and not splits:
            continue
        checked += 1
        try:
            # Two short reads have a strict per-page budget. Never let a
            # failed local check invalidate an otherwise usable full page.
            low = _read_line(page, row, 210, tessdata)
            high = _read_line(page, row, 355 if marks else 400, tessdata, thin=not marks)
        except Exception:
            continue
        changes = []
        for match, value in splits:
            # A correction must match both the hidden layer and an
            # independent read of these exact printed words.
            pattern = re.compile(r"\b" + value + r"\b")
            if pattern.search(low) or pattern.search(high):
                changes.append((match.start(), match.end(), value))
        for mark in marks:
            value = _anchored(text, mark, [low, high, original])
            if value:
                changes.append((mark.start(), mark.end(), value))
        for start, end, value in sorted(changes, reverse=True):
            text = text[:start] + value + text[end:]
        if changes:
            result[i] = dict(row, text=text)
    return result
