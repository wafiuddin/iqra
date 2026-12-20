"""Recognize Arabic-script pages without round-tripping text through PDF glyphs."""
from __future__ import annotations

import atexit
import json
import re
import select
import subprocess
from pathlib import Path

import pymupdf as fitz

from .storage import RTL_PYTHON

ARABIC = re.compile(r'[\u0620-\u063f\u0641-\u064a\u066e-\u06d3\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefc]')
_process = None
_directory = None


def predominantly_arabic_script(lines):
    text = " ".join(line["text"] for line in lines)
    count = len(ARABIC.findall(text))
    return count >= 3 and count * 2 >= sum(c.isalpha() for c in text)


def _close():
    global _process
    if _process is not None:
        _process.terminate()
        try:
            _process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            _process.kill()
            _process.wait()
        _process.stdin.close()
        _process.stdout.close()
        _process = None


atexit.register(_close)


def _read(pixels, codes, directory, *, boxes=None):
    # Extraction and metadata searches each run in their own single-book
    # process. Load models once and exchange only image bytes over local pipes.
    global _process, _directory
    if _process is None or _process.poll() is not None or _directory != directory:
        _close()
        _directory = directory
        _process = subprocess.Popen(
            [str(RTL_PYTHON), '-I', '-W', 'ignore::RuntimeWarning', str(Path(__file__).with_name('rtl_worker.py')), str(directory)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
    try:
        header = [codes, len(pixels)]
        if boxes:
            header.append(boxes)
        _process.stdin.write((json.dumps(header) + '\n').encode())
        _process.stdin.write(pixels)
        _process.stdin.flush()
        if not select.select([_process.stdout], [], [], 10 if boxes else 120)[0]:
            raise TimeoutError('Arabic-script recognition timed out')
        result = json.loads(_process.stdout.readline())
    except (ValueError, OSError):
        _close()
        raise
    if not result or not result['lines']:
        raise ValueError('Arabic-script recognition did not return text')
    return result


def review_crops(crops, directory):
    """Read selected boxes on the exact upright raster used by the first pass."""
    if not crops:
        return []
    pixels = crops[0][0]
    if not all(image is pixels for image, _ in crops):
        return []
    try:
        result = _read(pixels, ['ara'], directory, boxes=[box for _, box in crops])
    except (OSError, ValueError, RuntimeError):
        return []
    return result['lines'] if len(result['lines']) == len(crops) else []


def recognize(page, codes, directory, probe=(), *, retain_arabic=False):
    width, height = page.rect.width, page.rect.height
    scale = min(220 / 72, 3600 / max(width, height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    pixels = pix.tobytes('png')
    result = _read(pixels, codes, directory)
    lines = []
    low_confidence = set(result.get('low_confidence', ()))
    for index, (box, text) in enumerate(result['lines']):
        x0, y0, x1, y1 = (v / scale for v in box)
        lines.append({'text': text, 'bbox': (x0, y0, x1, y1), 'size': y1 - y0,
                      'centered': abs((x0 + x1 - width) / 2) < width * .15,
                      'width': width, 'height': height, 'dir': (1, 0),
                      '_rtl_model': result['code'], '_logical': not result['uncertain'] and index not in low_confidence})
        if retain_arabic and result['code'] == 'ara' and lines[-1]['_logical']:
            lines[-1]['_review_crop'] = (pixels, box)
    # A separate line of Latin prose or a missed line in mixed-mode OCR
    # needs review. Do not silently replace it with a guess in Arabic.
    for original in probe:
        if len(original['text'].strip()) < 4:
            continue
        top, bottom = original['bbox'][1::2]
        if not ARABIC.search(original['text']) or not any(
                top < line['bbox'][3] and bottom > line['bbox'][1] for line in lines):
            return probe
    return lines
