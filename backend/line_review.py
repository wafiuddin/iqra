"""Read-only OCR comparison. The editor owns all user-approved corrections."""
from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

import pymupdf as fitz
from PIL import Image, ImageOps
from pydantic import Field

from backend import rtl_ocr
from backend.models import StrictModel
from backend.storage import ROOT, book_dir, ocr_directory, resolve_ocr_language

FINAL_MAQSURA = re.compile(r"(?<=[ء-غف-ي])ى(?=$|[\s.,:;!?؛،؟…»”)\]])")
MAX_HAMZA_CHECKS = 12
MAX_DISPUTE_CHECKS = 6


class LineReviewRequest(StrictModel):
    page: int = Field(ge=1, le=1500)
    updated_at: str = Field(max_length=64)


def review(book, request):
    if request.updated_at != book["updated_at"]:
        raise ValueError("This book has changed. Reopen it before reviewing lines.")
    page = request.page
    codes = {item["code"] for item in book["warnings"] if page in item["pages"]}
    if "ocr_review" not in codes or book["settings"]["ocr"] == "off":
        raise ValueError("Choose a page with recognized text.")
    blocks = [{"id": b["id"], "text": b["text"]} for c in book["chapters"] for b in c["blocks"]
              if b["type"] in {"paragraph", "quote", "list-item", "footnote"}
              and b["source_page"] <= page <= b.get("source_end_page", b["source_page"])
              and not any(r.get("note_id") for r in b.get("runs", []))]
    if not blocks:
        raise ValueError("No editable OCR lines on this page. Try Edit chapters or Retry page.")
    renewed = "scan_layer_replaced" in codes
    language = resolve_ocr_language("eng" if renewed else book["settings"]["ocr_language"])
    if not language:
        raise ValueError("Install the recognition language for this book first.")
    # Never share a PyMuPDF document or the Jawi worker between requests.
    jawi = book.get("metadata", {}).get("language", "").lower().startswith("ms-arab")
    task = dict(page=page, blocks=blocks, language=language, renewed=renewed, check_hamza=not jawi)
    process = subprocess.run(
        [sys.executable, "-m", "backend.line_review", str(book_dir(book["id"]) / "source.pdf")],
        cwd=ROOT, input=json.dumps(task), capture_output=True, check=True, text=True, timeout=150,
    )
    return json.loads(process.stdout)


def _image(page):
    scale = min(285 / 72, 3200 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def _retry(image, language):
    """A separate page pass at a different sampling scale with improved contrast."""
    from backend.metadata import _ocr_lines

    image = ImageOps.autocontrast(image)
    with fitz.open() as temporary:
        target = temporary.new_page(width=image.width * 72 / 220, height=image.height * 72 / 220)
        target.insert_image(target.rect, pixmap=fitz.Pixmap(fitz.csGRAY, *image.size, image.tobytes(), False))
        return _ocr_lines(target, 0, language, ocr_directory())


def _read(page, language, renewed):
    from backend.metadata import _ocr_lines
    from backend.scan_cleanup import recognize_scan

    # Cleanup trials use temporary, upright PDF pages. Keep only the latest
    # trial's geometry and raster. Its page object expires inside recognize_scan.
    last = None

    def capture(target, *args):
        nonlocal last
        lines = _ocr_lines(target, *args, retain_arabic=True)
        if target is not page:
            last = (lines, _image(target))
        return lines

    if renewed:
        from backend.scan_text import read_layer
        rows = read_layer(page, language, 0, ocr_directory())
    else:
        rows = recognize_scan(page, 0, language, ocr_directory(), capture)
    if last and any(row.get("_scan_cleanup") for row in rows):
        rows, image = last
    else:
        image = _image(page)
        # A disputed name or digit deliberately prevented automatic cleanup.
        # Offer that pass as evidence only, with the unchanged scan beside it.
        if last:
            return rows, image, last[0]
    try:
        alternate = _retry(image, language)
    except (ValueError, RuntimeError, OSError):
        alternate = []
    return rows, image, alternate


def _locate(text, blocks):
    """Only a unique, unchanged sequence of complete words can be replaced."""
    match = None
    for block in blocks:
        value = block["text"]
        offset = value.find(text)
        if offset < 0:
            continue
        end = offset + len(text)
        if (match or value.find(text, offset + 1) >= 0
                or (offset and not value[offset - 1].isspace())
                or (end < len(value) and not value[end].isspace())):
            return None
        match = block["id"], offset, end
    return match


def _position(row):
    return sum(row["bbox"][1::2]) / (2 * row["height"])


def _alternative(row, others):
    """Reject low confidence, split or competing retry readings."""
    ranked = []
    for other in others:
        text = other["text"].strip()
        if (other.get("_logical") is False or not 0 < len(text) <= 512
                or abs(_position(row) - _position(other)) > .06):
            continue
        score = SequenceMatcher(None, row["text"], text).ratio()
        if score >= .70:
            ranked.append((score, text))
    ranked.sort(reverse=True)
    if not ranked or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < .10):
        return None
    return ranked[0][1]


def _reason(text, retry):
    if retry and retry != text:
        if re.findall(r"\d+", retry) != re.findall(r"\d+", text):
            return "Check the numbers"
        if re.search(r"[\u0600-\u06ff]", retry + text):
            return "Check dots and vowel marks"
        if re.findall(r"\b[A-Z][^\s]*", text) != re.findall(r"\b[A-Z][^\s]*", retry):
            return "Check names and capitals"
        return "Different readings"
    if re.search(r"^[l1][a-z]?\s|[a-z][1|][a-z]", text):
        return "Check similar letters and digits"
    return ""


def _lost_initial_capital(text, retry):
    """A bare I → l disagreement at the start of a word can corrupt a name."""
    return bool(retry and retry != text and len(retry) == len(text) and any(
        retry == text[:m.start()] + "l" + text[m.end():] for m in re.finditer(r"\bI(?=[a-z])", text)
    ))


def _crop(image, row):
    x0, y0, x1, y1 = row["bbox"]
    sx, sy = image.width / row["width"], image.height / row["height"]
    box = (max(0, int((x0 - 4) * sx)), max(0, int((y0 - 3) * sy)),
           min(image.width, int((x1 + 4) * sx)), min(image.height, int((y1 + 3) * sy)))
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    clip = image.crop(box)
    clip.thumbnail((1500, 260))
    output = io.BytesIO()
    clip.save(output, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()


def _hamza_forms(text):
    return {text[:m.start()] + "ئ" + text[m.end():] for m in FINAL_MAQSURA.finditer(text)}


def _arabic_letters(text):
    return all("ء" <= c <= "ي" for c in text if c.isalpha())


def _disputed_word(text, retry):
    """Consider one Arabic word only. Leave numbers, marks and punctuation alone."""
    saved, proposed = text.split(), retry.split()
    if len(saved) != len(proposed) or retry in _hamza_forms(text):
        return None
    changed = [i for i, (a, b) in enumerate(zip(saved, proposed)) if a != b]
    if len(changed) != 1:
        return None
    i = changed[0]
    if any(c.isdigit() or unicodedata.combining(c) for c in saved[i] + proposed[i]):
        return None
    if re.sub("[ء-غف-ي]", "", text) != re.sub("[ء-غف-ي]", "", retry):
        return None
    return i


def _supports_saved(text, retry, variants):
    """Only withhold a disputed proposal when the crop readings favor the saved line."""
    if len(variants) != 3 or any(value == retry for value, _ in variants):
        return False
    if sum(value == text and .80 <= score <= 1 for value, score in variants) >= 2:
        return True

    # A lost hamza can occur in a name. Require all three readings to confirm
    # that same word and at least one to reproduce the entire saved sentence.
    words = text.split()
    index = _disputed_word(text, retry)
    if index is None or not any(value == text for value, _ in variants):
        return False
    word, other = words[index], retry.split()[index]
    loss = ((word.startswith("أ") and other == "ا" + word[1:]) or word in _hamza_forms(other))
    if not loss:
        return False
    for value, score in variants:
        observed = value.split()
        if not .70 <= score <= 1 or len(observed) != len(words) or observed[index] != word:
            return False
    return True


def _check_arabic(candidates):
    """Share one batch between matching and disputed lines, with separate limits."""
    readings = rtl_ocr.review_crops([crop for _, crop in candidates], ocr_directory())
    for (line, _), variants in zip(candidates, readings):
        text = line["text"]
        if text != line["retry"]:
            if _supports_saved(text, line["retry"], variants):
                line["retry"] = None  # Keep the warning and original crop for manual review.
            continue
        allowed = _hamza_forms(text)
        choices = {retry for retry, score in variants if .80 <= score <= 1 and retry in allowed}
        if len(choices) == 1:
            line.update(retry=choices.pop(), reason="Check the final hamza")


def compare(page, blocks, language, renewed=False, check_hamza=True):
    rows, image, alternatives = _read(page, language, renewed)
    counts = Counter(row["text"].strip() for row in rows)
    candidates = []
    for number, row in enumerate(rows[:180], 1):
        text = row["text"].strip()
        if 3 <= len(text) <= 512 and counts[text] == 1:
            target = _locate(text, blocks)
            if target:
                candidates.append((number, row, target))
    lines = []
    hamza, disputes = [], []
    # The RTL worker selects one language for the entire page. Never use
    # an Arabic probe on a Jawi reading, even when the two strings coincide.
    codes = language.split("+")
    arabic = (check_hamza and "ara" in codes
              and all(r.get("_rtl_model") == "ara" for r in alternatives))
    for number, row, (block, start, end) in candidates:
        text = row["text"].strip()
        if any(i != number and key == block and a < end and b > start
               for i, _, (key, a, b) in candidates):
            continue
        retry = _alternative(row, alternatives[:180])
        crop = _crop(image, row)
        if crop:
            reason = _reason(text, retry)
            if "ind" in codes and _lost_initial_capital(text, retry):
                retry, reason = None, "Check similar letters and digits"
            lines.append(dict(number=number, block=block, text=text, retry=retry, image=crop,
                              reason=reason))
            if (arabic and retry and _arabic_letters(text)
                    and row.get("_rtl_model") == "ara" and row.get("_logical") and row.get("_review_crop")
                    and _arabic_letters(retry)):
                if retry == text and len(hamza) < MAX_HAMZA_CHECKS and FINAL_MAQSURA.search(text):
                    hamza.append((lines[-1], row["_review_crop"]))
                elif retry != text and len(disputes) < MAX_DISPUTE_CHECKS and _disputed_word(text, retry) is not None:
                    disputes.append((lines[-1], row["_review_crop"]))
    if hamza or disputes:
        _check_arabic(hamza + disputes)
    lines.sort(key=lambda line: not line["reason"])
    return {"lines": lines[:80], "skipped": len(rows) - min(len(lines), 80)}


if __name__ == "__main__":
    task = json.load(sys.stdin)
    with fitz.open(sys.argv[1]) as doc:
        result = compare(doc[task["page"] - 1], task["blocks"], task["language"], task["renewed"],
                         check_hamza=task["check_hamza"])
    print(json.dumps(result))
