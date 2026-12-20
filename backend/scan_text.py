"""Recover printed prose when a scan carries a damaged invisible search layer."""
from __future__ import annotations

import re
from collections import Counter
from statistics import median

import pymupdf as fitz
from PIL import Image

from .metadata import _page_lines
from .scan_review import review_rows, suspicious_prose

# Distinguish corruption inside words from ordinary punctuation, proper names,
# contractions, decimal numbers, apostrophes and accented letters.
_INTRUSION = re.compile(r"[A-Za-z][~<>|\\()!•0-9][A-Za-z]")
_BROKEN = re.compile(_INTRUSION.pattern + r"|[a-z][.][a-z]")
_COMMON = {"the", "and", "of", "is", "to", "in", "for", "this", "that", "with", "from", "are", "was"}


def damaged(text):
    tokens = text.split()
    count = sum(bool(_BROKEN.search(token)) or not any(c.isalnum() for c in token)
                and len(token) > 1 for token in tokens)
    return count >= max(3, len(tokens) * .025)


def hidden(page):
    """Visible lettering on top of a background must never trigger a retry."""
    spans = page.get_texttrace()
    return bool(spans) and all(span["type"] == 3 for span in spans)


def scan_language(doc, selected, settings, languages):
    """Sample a bounded set of pages. Don't penalize ordinary born-digital PDFs."""
    if (settings.get("mode") == "facsimile" or settings.get("ocr", "auto") != "auto"
            or settings.get("ocr_language", "auto") not in ("auto", "eng")
            or "eng" not in (languages or "").split("+")):
        return None
    probes = set(selected[:16] + selected[::max(1, len(selected) // 16)][:16])
    words, bad, scanned = [], 0, 0
    for idx in sorted(probes):
        page = doc[idx]
        if not any(abs(fitz.Rect(img["bbox"]) & page.rect) >= .8 * abs(page.rect)
                   for img in page.get_image_info()):
            continue
        text = page.get_text()
        if not text.strip() or not hidden(page):
            continue
        scanned += 1
        words.extend(re.findall(r"[^\W\d_]+", text.casefold()))
        # Dotted abbreviations, web addresses and decorative separators
        # alone must never trigger another OCR pass across the book.
        bad += int(damaged(text) and sum(bool(_INTRUSION.search(token))
                                        for token in text.split()) >= 2)
    # Require corruption on multiple scans and a strong language signal.
    # An isolated formula or a page of unfamiliar names is insufficient.
    if (bad >= 2 and scanned >= 3 and len(words) >= 100
            and sum(word in _COMMON for word in words) >= .08 * len(words)):
        return "eng"
    return None


def white_sheet(page, path):
    """Only discard a uniformly white scan. Keep even a faint mark or border."""
    with Image.open(path) as preview:
        if not all(lo == 255 for lo, _ in preview.convert("RGB").getextrema()):
            return False
    # A thumbnail can lose a faint line. Check the original pixels as well.
    images = page.get_images()
    if len(images) != 1:
        return False
    xref, mask, width, height = images[0][:4]
    if not xref or mask or width * height > 32_000_000:
        return False
    pix = fitz.Pixmap(page.parent, xref)
    return (pix.n in (1, 3) and not pix.alpha
            and pix.samples.count(b"\xff") == width * height * pix.n)


def read_layer(page, language, flags, tessdata):
    # Do one full-page read. A second title crop can cut through ordinary prose,
    # and the body can run closer to the bottom than a digital print margin.
    dpi = max(1, min(300, int(3400 * 72 / max(page.rect.width, page.rect.height))))
    textpage = page.get_textpage_ocr(flags=flags, language=language, dpi=dpi,
                                     full=True, tessdata=str(tessdata))
    return _page_lines(page, page.get_text("dict", flags=flags, textpage=textpage))


def replacement(page, original, language, flags, tessdata):
    """Return new rows only if the printed text corroborates the old content."""
    rows = read_layer(page, language, flags, tessdata)
    after = " ".join(row["text"] for row in rows)
    if not after.strip() or len(after) < len(original) * .72 or damaged(after):
        return []

    def tokens(text):
        return Counter(re.findall(r"[^\W_]+", text.casefold()))

    old, new = tokens(original), tokens(after)
    # Broken scans can still supply a reliable subset. Reject an unrelated
    # layer, lost paragraphs and stray lettering from diagrams.
    overlap = sum((new & old).values())
    if overlap < sum(old.values()) * (.32 if damaged(original) else .68):
        return []
    rows = corroborate(rows, original)
    if page is not None and language == "eng":
        rows = review_rows(page, rows, original, tessdata)
    return [dict(row, _ocr=True, block=100000 + i, line=0, runs=[{"text": row["text"]}])
            for i, row in enumerate(rows)]


_WORD = re.compile(r"[^\W_]+[\]}|]*|\|")
_SUSPECT = re.compile(r"[\]}|]|\b1[a-z]|[a-z][A-Z][a-z]")


def _alternatives(word):
    """Only consider narrow OCR confusions. Never guess a dictionary word."""
    if word == "|":
        return {"I"}
    if word.endswith(("]", "|", "}")) and word[:-1].isalpha():
        stem = word[:-1]
        values = {stem + "l", stem + "t"}
        if stem.endswith("l"):
            values.add(stem)
        if word.endswith("}"):
            values.add(stem)  # Replace a brace only with matching punctuation below.
        return values
    if word.startswith("1"):
        return {"t" + word[1:]}
    if "J" in word[1:]:
        return {word.replace("J", "l")}
    return set()


def corroborate(rows, original):
    """Use the old layer as a second witness for damaged letters or lost spaces."""
    fresh = " ".join(row["text"] for row in rows)
    if not _SUSPECT.search(fresh):
        return rows
    source = list(_WORD.finditer(original))
    recognized = list(_WORD.finditer(fresh))
    context = set()
    split = {}
    for i, token in enumerate(source):
        word = token[0]
        if i:
            context.add((source[i - 1][0], word))
        for j in range(i + 1, min(i + 3, len(source))):
            if not original[source[j - 1].end():source[j].start()].isspace():
                break
            words = tuple(x[0] for x in source[i:j + 1])
            split.setdefault("".join(words), set()).add(words)

    changes = {}
    for i, match in enumerate(recognized):
        word = match[0]
        if not _SUSPECT.search(word):
            continue
        # Preserve editorial brackets, even when they contain several words.
        # A stray opening mark deep in an earlier sentence can itself
        # be OCR for a capital I. Keep the guard local to this passage.
        prefix = fresh[max(0, match.start() - 180):match.start()]
        if prefix.rfind("[") > prefix.rfind("]"):
            continue
        previous = recognized[i - 1][0] if i else None
        following = recognized[i + 1][0] if i + 1 < len(recognized) else None
        if (previous, word) in context or (word, following) in context:
            continue
        options = {(v,) for v in _alternatives(word)}
        if re.search(r"[a-z][A-Z][a-z]", word):
            options.update(split.get(word, ()))
        supported = {" ".join(v) for v in options if (previous, v[0]) in context or (v[-1], following) in context}
        if len(supported) == 1:
            value = supported.pop()
            if word.endswith("}") and value == word[:-1]:
                if value + ")" not in original:
                    continue
                value += ")"
            changes[match.start()] = value
    if not changes:
        return rows
    result = []
    offset = 0
    for row in rows:
        text = _WORD.sub(lambda m: changes.get(offset + m.start(), m[0]), row["text"])
        result.append(dict(row, text=text))
        offset += len(row["text"]) + 1
    return result


def _center(row):
    return (row["bbox"][1] + row["bbox"][3]) / 2


def prose_rows(lines, body_size):
    """Recover justified rows split at word spaces, and measure local line pitch."""
    if not lines:
        return lines
    rows = []
    for line in sorted(lines, key=_center):
        if not rows or abs(_center(rows[-1][0]) - _center(line)) > body_size * .42:
            rows.append([])
        rows[-1].append(line)
    result = []
    for row in rows:
        parts = sorted(row, key=lambda item: item["bbox"][0])
        for i, line in enumerate(parts):
            if i and _isolated_mark(result[-1], line, body_size):
                continue
            if i and _joinable(result[-1], line, body_size):
                prior = result[-1]
                prior["bbox"] = tuple(fitz.Rect(prior["bbox"]) | fitz.Rect(line["bbox"]))
                prior["text"] += " " + line["text"]
                prior["runs"] = [{"text": prior["text"]}]
            else:
                result.append(dict(line, _ink_size=line["size"]))

    speakers = [line for line in result if re.match(r"^[A-Z]:\s", line["text"])]
    if len(speakers) >= 2:
        for line in speakers:
            line["_speaker_start"] = True
    body = [line for line in result if len(line["text"]) >= 25]
    if len(body) < 4:
        _short_references(result, body_size)
        return result
    size = median(l["size"] for l in body)
    distances = [_center(b) - _center(a) for a, b in zip(result, result[1:])
                 if size * .8 < _center(b) - _center(a) < size * 2.15]
    if len(distances) < 3:
        return result
    pitch = median(distances)
    # In a scan font sizes reflect the measured ink box. A PDF can even
    # change physical dimensions in mid-chapter. Normalize only body rows.
    right = sorted(line["bbox"][2] for line in body)[int((len(body)-1) * .8)]
    left = min(line["bbox"][0] for line in body)
    for i, line in enumerate(result):
        if (i + 1 < len(result) and line["text"][:1].isupper()
                and line["text"][-1:] not in ".?!:;," and len(line["text"]) <= 80
                and .8 * size <= line["size"] <= 1.35 * size
                and abs(line["bbox"][0] - left) < size * .45
                and line["bbox"][2] < right - size * 2
                and (i or all(w[0].isupper() or len(w) <= 4 for w in line["text"].split()))
                and (not i or line["bbox"][1] - result[i - 1]["bbox"][3] > pitch)
                and result[i + 1]["bbox"][1] - line["bbox"][3] > pitch * .6):
            line["_scan_subheading"] = True
            continue
        if not (.68 * size <= line["size"] <= 1.2 * size):
            continue
        line["size"] = body_size
        if i == 0:
            continue
        prev = result[i - 1]
        if prev["size"] != body_size or prev.get("_scan_subheading"):
            continue
        gap = _center(line) - _center(prev)
        inset = line["bbox"][0] - prev["bbox"][0]
        # A dialogue label can hang to the left of its wrapped response.
        if (re.match(r"^[A-Z]:\s", prev["text"]) and not re.match(r"^[A-Z]:\s", line["text"])
                and .8 * size < inset < 2.4 * size and .7 * pitch < gap < 1.15 * pitch
                and prev["bbox"][2] >= right - 3 * size):
            line["_prose_wrap"] = True
        # A distinct indent, paragraph gap or short previous row survives.
        if (.78 * pitch <= gap <= 1.22 * pitch and -2.6 * size < inset < size * .7
                and prev["bbox"][2] >= right - size * 2
                and prev["bbox"][2] - prev["bbox"][0] >= size * 14):
            line["_prose_wrap"] = True
    return result


def _short_references(rows, size):
    """A short final bibliography page may lack enough rows to measure pitch."""
    if len(rows) < 3 or sum(bool(re.search(r"\b(?:18|19|20)\d{2}[.,]?$", row["text"])) for row in rows) < 2:
        return
    for i, line in enumerate(rows[1:], 1):
        prev = rows[i - 1]
        if (re.search(r"\b(?:18|19|20)\d{2}[.,]?$", line["text"])
                and 2.5 * size < line["bbox"][0] - prev["bbox"][0] < 5 * size
                and 0 <= line["bbox"][1] - prev["bbox"][3] < size
                and len(prev["text"]) > 45):
            line["_prose_wrap"] = True
    first = rows[0]
    if (first["text"].isupper() and len(first["text"]) < 45
            and rows[1]["bbox"][1] - first["bbox"][3] > size
            and first["size"] > rows[1]["size"]):
        first["_scan_subheading"] = True


def split_star_note(rows, height):
    """Require one reference and a detached, smaller note band on the same scan."""
    if sum(row["text"].count("*") for row in rows) != 2:
        return rows, []
    start = next((i for i, row in enumerate(rows) if re.match(r"^\*\s+\w", row["text"])), None)
    if not start or start < 4 or rows[start]["bbox"][1] < height * .7:
        return rows, []
    body, note = rows[:start], rows[start:]
    size = median(line.get("_ink_size", line["size"]) for line in body)
    ref = next((row for row in body if re.search(r"\S\*$", row["text"])), None)
    if (not ref or note[0]["bbox"][1] - body[-1]["bbox"][3] < size
            or any(line.get("_ink_size", line["size"]) > size * .9 for line in note)):
        return rows, []
    ref["runs"] = [{"text": ref["text"][:-1]}, {"text": "*", "superscript": True}]
    return body, [("*", note)]


def _joinable(a, b, size):
    # Italic and upright runs can have overlapping recognition boxes.
    gap = b["bbox"][0] - a["bbox"][2]
    punctuation = bool(re.fullmatch(r"[.…]+", b["text"]))
    return (-size * 1.8 < gap <= size * 2.4 and b["bbox"][2] > a["bbox"][2]
            and max(a["size"], b["size"]) <= size * 1.4
            and (punctuation or abs(a["size"] - b["size"]) < size * .45))


def _isolated_mark(a, b, size):
    # A detached scratch far past the end of a sentence can be recognized
    # as a lowercase letter with a wildly oversized font for its ink box.
    x, top, _, bottom = b["bbox"]
    return (re.fullmatch(r"[a-z]", b["text"]) and x - a["bbox"][2] > 8 * size
            and b["size"] > 1.55 * (bottom - top) and b["size"] > size * 1.7
            and a["text"].endswith((".", "?", "!")))


def display_title(lines):
    """A sparse stack of large capitals is usually designed title artwork."""
    return len(lines) <= 12 and sum(
        line["text"].isupper() and line["size"] >= 14 for line in lines
    ) >= 3


def eligible(page, text):
    letters = [c for c in text if c.isalpha()]
    return (bool(letters) and sum(c.isascii() for c in letters) >= .9 * len(letters)
            and hidden(page))
