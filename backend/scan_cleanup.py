"""Retry weak image-only OCR on a temporary upright, higher-contrast copy."""
from __future__ import annotations

from collections import Counter
from itertools import accumulate
import re
import unicodedata

import pymupdf as fitz
from PIL import Image, ImageDraw


def _legibility(line):
    """A weak signal for prose in the five default models, never a spelling correction."""
    if not line.get("_logical", True) or abs(line.get("dir", (1, 0))[1]) > .1:
        return 0
    words = line["text"].split()
    readable = 0
    for word in words:
        stem = word.strip(".,:;!?؟،–—-()“”‘’«»").replace("-", "").replace("'", "")
        stem = "".join(c for c in stem if not unicodedata.combining(c))
        if len(stem) < 2 or not stem.isalpha():
            continue
        # Upside-down Latin text produces many internal capitals and symbols.
        # Arabic-script text also has a confidence gate from the line reader.
        if line.get("_logical") or (stem[1:].islower() and re.search("[aeiou]", stem, re.I)):
            readable += len(word)
    return readable / max(1, sum(map(len, words)))


def _evidence(lines, mask, rect):
    remaining = mask.copy()
    draw = ImageDraw.Draw(remaining)
    scores = []
    overlap = False
    tall = 0
    previous = None
    for line in lines:
        scores.append(_legibility(line))
        box = fitz.Rect(line["bbox"])
        if previous and abs(box & previous) > .5 * abs(box):
            overlap = True
        # The bounding rectangle around a sloping line is taller than the
        # underlying print. Multiple such rows can hide real paragraph gaps.
        if not line.get("_scan_cleanup") and box.height * len(line["text"]) > 3.5 * box.width:
            tall += 1
        previous = box
        source = fitz.Rect(line.get("_source_bbox", box)) & rect
        if source.is_empty:
            continue
        x0, y0, x1, y1 = source
        sx, sy = mask.width / rect.width, mask.height / rect.height
        draw.rectangle((x0 * sx - 1, y0 * sy - 1, x1 * sx + 1, y1 * sy + 1), fill=0)
    covered = 1 - remaining.histogram()[255] / max(1, mask.histogram()[255])
    return sum(scores) / max(1, len(scores)), covered, overlap or tall >= max(3, len(lines) / 2)


def _projection(mask):
    """Average horizontal ink density at inked pixels. Aligned text has strong peaks."""
    rows = mask.resize((1, mask.height), Image.Resampling.BOX).tobytes()
    strength = mask.width * sum(v * v for v in rows) / max(sum(rows), 1)
    last = bands = 0
    for y, value in enumerate(rows):
        if value >= 10:
            if y - last > max(3, mask.height * .006):
                bands += 1
            last = y
    return strength, bands


def _angles(mask, faded, weak):
    def best(image, angles):
        return max((*_projection(image.rotate(a)), a) for a in angles)

    coarse = range(-6, 7, 2)
    across = best(mask, coarse)
    vertical = mask.transpose(Image.Transpose.ROTATE_90)
    down = best(vertical, coarse)
    if max(across[0], down[0]) < 1.5 * min(across[0], down[0]):
        return ()
    sideways = down[0] > across[0]
    image = vertical if sideways else mask
    angle = (down if sideways else across)[2]
    strength, bands, skew = best(image, [angle + i / 2 for i in range(-2, 3)])
    if bands < 3:
        return ()
    if abs(skew) < 1 or strength < 1.15 * _projection(image)[0]:
        skew = 0
    if sideways:
        return (skew - 90, skew + 90)
    if skew or faded:
        return (skew, skew + 180) if weak else (skew,)
    return (180,) if weak else ()


def _trial(page, angle, contrast, language, flags, tessdata, recognize):
    # Keep the entire rotated page, including its corners. Bound both the
    # temporary raster and the second 220 dpi render inside the OCR engine.
    dpi = 220 / 72
    rotation = fitz.Matrix(-angle)
    bounds = page.rect * rotation
    scale = min(dpi, 3200 / max(bounds.width, bounds.height))
    transform = rotation * fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=transform, colorspace=fitz.csGRAY, alpha=False)
    offset = (pix.x, pix.y, pix.x, pix.y)
    if contrast:
        low, high = contrast
        image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        image = image.point(lambda i: (i - low) * 255 / (high - low))
        pix = fitz.Pixmap(fitz.csGRAY, *image.size, image.tobytes(), False)

    with fitz.open() as copy:
        target = copy.new_page(width=pix.width / dpi, height=pix.height / dpi)
        target.insert_image(target.rect, pixmap=pix)
        lines = [dict(line) for line in recognize(target, flags, language, tessdata)]
        layout = target.rect.torect(page.rect)
        for line in lines:
            # Paragraphs and margin checks require upright coordinates. Artwork
            # checks need the inverse transform back onto the unedited PDF.
            box = fitz.Rect(line["bbox"])
            source = (box * fitz.Matrix(dpi, dpi) + offset) * ~transform
            box = box * layout
            line.update(bbox=tuple(box), size=line["size"] * layout.d,
                        width=page.rect.width, height=page.rect.height,
                        _source_bbox=tuple(source & page.rect), _scan_cleanup=True)
        return lines


def _anchors(lines, all_words=False):
    """Protect names, digits, Jawi letters and marks in already readable lines."""
    return Counter(token.casefold() for line in lines if all_words or _legibility(line) >= .8
                   for token in re.findall(r"[\w\u064b-\u065f\u0670]+", line["text"])
                   if all_words or token.istitle() or any(c.isdigit() or ord(c) >= 0x600 for c in token))


def _retry(page, lines, flags, language, tessdata, recognize):
    scale = min(1.5, 680 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    cumulative = list(accumulate(image.histogram()))
    low, high = (next(i for i, n in enumerate(cumulative) if n >= cumulative[-1] * p)
                 for p in (.004, .8))
    if high < 140 or high - low < 10:
        return lines
    mask = image.point(lambda v: 255 if v < (low + high) / 2 else 0)
    if not .004 <= mask.histogram()[255] / cumulative[-1] <= .2:
        return lines
    quality, coverage, layout_issue = _evidence(lines, mask, page.rect)
    weak = quality < .76
    if not weak and coverage >= .9 and not layout_issue:
        return lines
    contrast = (low, high) if low > 140 or high - low < 100 else None
    angles = _angles(mask, contrast, weak)
    for angle in angles:
        try:
            trial = _trial(page, angle, contrast, language, flags, tessdata, recognize)
        except TimeoutError:
            break
        except (RuntimeError, OSError, ValueError):
            continue
        if len(trial) < 3 or any(line.get("_logical") is False for line in trial):
            continue
        score, covered, distorted = _evidence(trial, mask, page.rect)
        if score < max(.8, quality - .05) or covered < .9 or distorted:
            continue
        if not (score > quality + .12 or covered > coverage + .1 or layout_issue):
            continue
        if abs(angle) < 10 and _anchors(lines) - _anchors(trial, all_words=True):
            continue
        return trial
    if angles and 80 < abs(angles[0]) < 100 and quality < .45:
        # The original pass read vertical columns as horizontal fragments.
        # With neither turn trustworthy, let extraction preserve the full sheet.
        return []
    return lines


def recognize_scan(page, flags, language, tessdata, recognize):
    """Run the existing reader first. Never mutate the PDF or its first OCR result."""
    if page.rotation or not set(language.split("+")) <= {"eng", "msa", "ind", "ara", "jawi"}:
        return recognize(page, flags, language, tessdata)
    try:
        lines = recognize(page, flags, language, tessdata)
    except ValueError:
        # The Arabic-script reader signals a page without readable lines this way.
        lines = _retry(page, [], flags, language, tessdata, recognize)
        if not lines:
            raise
        return lines
    return _retry(page, lines, flags, language, tessdata, recognize)
