"""Conservative, local PDF extraction for editable, reflowable books.

PDFs describe painted pages, not books. The engine therefore preserves uncertain
pages and reports its decisions rather than silently throwing their content away.
Only call this module in a worker process: MuPDF is not thread-safe.
"""
from __future__ import annotations

import collections
import re
import unicodedata
from pathlib import Path
import json
from typing import Any, Optional

import pymupdf as fitz
from PIL import Image, ImageDraw
from . import page_layout, quality, scan_text, table_layout
from .openings import join_split_subheads, repair_opening, repair_references
from .scan_chapters import filter_page_bookmarks, scan_sections, restore_scan_heading
from .scan_margins import mark_scan_margins
from .numbered_margins import mark_numbered_margins
from .contents_matching import match_printed_contents
from .contents import CONTENTS_HEADING, extract_contents, extract_index
from .structured_text import refine_structured_blocks
from .branding import title_page_mark
from .print_layout import masked_blank, note_continuation, paper_mask, photo_captions, recover_note_band, split_notes, visible_link
from .rtl_ocr import ARABIC
from .columns import divided_sections, framed_columns, ruled_columns, three_columns, uneven_columns
from .word_wrap import join_runs as _join_runs, printed_compounds, year_continuation
from .native_rtl import native_text_dict
from .storage import ocr_directory, resolve_ocr_language


MAX_PAGES = 1500
CHAPTER_RE = re.compile(
    r"^(?:(?:chapter|part|book|section|appendix)\s+(?:\d+|[ivxlcdm]+|[a-z]+)\b"
    r"|prologue\b|epilogue\b|introduction$|foreword$|preface$|afterword$|acknowledg(?:e)?ments$)",
    re.I,
)
BULLET_RE = re.compile(r"^[•●▪◦‣]\s+")


def _area(rect: Any) -> float:
    return max(0, rect.width) * max(0, rect.height)


def _progress(path: Optional[str], percent: int, stage: str) -> None:
    if not path:
        return
    target = Path(path)
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_text(json.dumps({"progress": percent, "stage": stage}), encoding="utf-8")
    temp.replace(target)


def _clean(text: str) -> str:
    # Preserve accents and semantic Unicode; expand only typographic ligatures.
    text = text.translate(str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st", "\u00ad": ""}))
    return "".join(c for c in text if c in "\t\n" or unicodedata.category(c) not in {"Cc", "Cs"})


def _runs_for_line(line: dict) -> list[dict]:
    result = []
    for span in line.get("spans", []):
        text = _clean(span.get("text", ""))
        if not text:
            continue
        flags = span.get("flags", 0)
        result.append({"text": text, "bold": bool(flags & 16), "italic": bool(flags & 2), "superscript": bool(flags & 1)})
    if result:
        result[0]["text"] = result[0]["text"].lstrip()
        result[-1]["text"] = result[-1]["text"].rstrip()
    return [r for r in result if r["text"]]


def _text(runs: list[dict]) -> str:
    return "".join(r["text"] for r in runs)


def _continued_runs(left, right, settings, previous):
    return _join_runs(left, right, settings.get("dehyphenate", True),
                      soft=previous.get("_soft", False), compounds=settings.get("_compounds", ()))


def _upright_rotation(page: Any, data: dict) -> Optional[fitz.Matrix]:
    """Return a display transform only for uniformly upright, text-only pages."""
    if (not page.rotation or page.get_drawings() or page.get_links()
            or page.first_annot or page.first_widget or page.get_image_info()):
        return None
    matrix = page.rotation_matrix
    origin = fitz.Point(0, 0) * matrix
    for block in data["blocks"]:
        for line in block.get("lines", []):
            # A baseline is a direction, so remove the matrix translation.
            direction = fitz.Point(*line["dir"]) * matrix - origin
            if (line.get("wmode") or "_logical" in line or abs(direction - fitz.Point(1, 0)) > .01
                    or any(unicodedata.bidirectional(c) in ("R", "AL")
                           for span in line["spans"] for c in span["text"])):
                return None
    return matrix


def _unresolved_rotation(page: Any, info: dict) -> bool:
    """Native rows still point sideways or backwards in PDF coordinates."""
    if not page.rotation or info["ocr"] or info["scan"] or info["page_image"] or info["layered"]:
        return False
    rows = info["lines"]
    return (any(row["dir"][0] < -.99 or abs(row["dir"][1]) > .1 for row in rows)
            and not any(row.get("_logical") is not None or any(
                unicodedata.bidirectional(c) in ("R", "AL") for c in row["text"]) for row in rows))


def _lines(data: dict, rotation: Optional[fitz.Matrix] = None) -> list[dict]:
    result = []
    for block_no, block in enumerate(data.get("blocks", [])):
        if block.get("type") != 0:
            continue
        for line_no, line in enumerate(block.get("lines", [])):
            runs = _runs_for_line(line)
            if not runs or not _text(runs).strip():
                continue
            weights = [(span.get("size", 12), len(span.get("text", ""))) for span in line.get("spans", [])]
            size = sum(s * n for s, n in weights) / max(1, sum(n for _, n in weights))
            # Normalize before grouping fragments. On quarter turns, distinct
            # rows can otherwise look like parts of the same baseline.
            bbox = tuple(line["bbox"]) if rotation is None else tuple(fitz.Rect(line["bbox"]) * rotation)
            direction = tuple(line.get("dir", (1, 0))) if rotation is None else (1, 0)
            previous = result[-1] if result and result[-1]["block"] == block_no else None
            # Justification can make MuPDF split one visual line at a wide word
            # space. Reunite adjacent fragments before paragraph reconstruction.
            if (previous and "_logical" not in line and previous.get("_logical") is None
                and abs(bbox[1] - previous["bbox"][1]) < max(1, size * .15)
                and 0 <= bbox[0] - previous["bbox"][2] <= size * 1.5
                and abs(size - previous["size"]) < size * .2):
                previous["runs"] = _join_runs(previous["runs"], runs, False)
                previous["text"] = _text(previous["runs"])
                previous["bbox"] = (previous["bbox"][0], min(previous["bbox"][1], bbox[1]), bbox[2], max(previous["bbox"][3], bbox[3]))
            else:
                result.append({"text": _text(runs), "runs": runs, "bbox": bbox, "size": size,
                               "block": block_no, "line": line_no, "dir": direction,
                               "_logical": line.get("_logical")})
            # _clean strips discretionary marks. Keep the hint only on this
            # physical row so an unrelated paragraph can never consume it.
            result[-1]["_soft"] = "".join(span.get("text", "") for span in line["spans"]).rstrip().endswith("\u00ad")
    return result


def _native_lines(page: Any, flags: int) -> list[dict]:
    """Recover real spaces in tracked display lettering without changing prose."""
    data = native_text_dict(page, flags)
    rotation = _upright_rotation(page, data)
    lines = _lines(data, rotation)
    tracked = [l for l in lines if l["text"].isupper()
               and re.search(r"(?:\b[A-Z]\s+){3}[A-Z]\b", l["text"])]
    if tracked:
        # The regular pass inserts synthetic spaces between widely spaced
        # glyphs. Inhibit only those spaces, retaining explicit word breaks.
        raw = _lines(native_text_dict(page, flags | fitz.TEXT_INHIBIT_SPACES), rotation)
        by_position = {(l["block"], l["line"]): l for l in raw}
        for line in tracked:
            native = by_position.get((line["block"], line["line"]))
            if not native:
                continue
            letters = "".join(line["text"].split())
            if letters != "".join(native["text"].split()):
                continue
            # Don't concatenate long titles if the PDF supplied no word spaces.
            if len(letters) <= 16 or len(native["text"].split()) > 1:
                line.update(text=native["text"], runs=native["runs"])
    return lines


def _margin_key(text: str) -> str:
    key = re.sub(r"\s+", " ", text).strip().casefold()
    # A press font may encode the vertical rule as a private-use glyph.
    # Strip the changing folio only from the repetition key, never from prose.
    folio = r"(?:\d{1,4}|[ivxlcdm]{1,8})"
    rule = r"\s*[|¦·•–—\ue000-\uf8ff]\s*"
    if len(key) >= 8:
        key = re.sub(rf"^{folio}{rule}|{rule}{folio}$", "", key)
    if re.fullmatch(r"page\s+\d+(?:\s*(?:of|/)\s*\d+)?", key) or re.search(r"\.(?:indd|idml|qxd)\b", key):
        return re.sub(r"\d+", "#", key)
    return key


def _margin_region(line: dict, height: float, width: Optional[float] = None) -> Optional[str]:
    if width and line["bbox"][2] < width * .06:
        return "left"
    if width and line["bbox"][0] > width * .94:
        return "right"
    return "top" if line["bbox"][3] < height * .16 else "bottom" if line["bbox"][1] > height * .84 else None


def _core_text(line: dict, page: Any) -> bool:
    x0, y0, x1, y1 = line["bbox"]
    return (x1 > page.rect.width * .06 and x0 < page.rect.width * .94
            and y0 > page.rect.height * .025 and y1 < page.rect.height * .92
            and abs(line.get("dir", (1, 0))[1]) < .15)


def _content_drawings(page: Any, lines: Optional[list[dict]] = None) -> list[dict]:
    """Exclude off-page press marks and vector paths already explained by text."""
    content = fitz.Rect(page.rect.width * .035, page.rect.height * .025, page.rect.width * .965, page.rect.height * .92)
    result = []
    for drawing in page.get_drawings():
        rect = fitz.Rect(drawing["rect"])
        if ((rect + (-.5, -.5, .5, .5)) & content).is_empty:
            continue
        # Imposition/trim frames extend past all four edges; they are not artwork.
        if rect.x0 < 0 and rect.x1 > page.rect.width and rect.y0 < 0 and rect.y1 > page.rect.height * .95:
            continue
        if lines and _area(rect):
            overlaps = [_area(rect & fitz.Rect(line["bbox"])) for line in lines]
            if max(overlaps, default=0) > _area(rect) * .74 or (sum(overlaps) > _area(rect) * .58 and sum(a > 0 for a in overlaps) >= 3):
                continue
        result.append(drawing)
    return result


def _recognize_page(page: Any, native_lines: list[dict], flags: int, language: str, tessdata: Path, *, scan: bool = False) -> list[dict]:
    # Shared multi-pass recognition recovers large outlined display titles which
    # Tesseract's full-page segmentation can miss. Native prose is kept verbatim.
    from .metadata import _ocr_lines
    from .scan_cleanup import recognize_scan
    recognized = (recognize_scan(page, flags, language, tessdata, _ocr_lines) if scan and not native_lines
                  else _ocr_lines(page, flags, language, tessdata))
    merged = [dict(line) for line in native_lines]
    for index, line in enumerate(recognized):
        if not _core_text(line, page):
            continue
        rect = fitz.Rect(line["bbox"])
        if any(_area(rect & fitz.Rect(existing["bbox"])) > _area(rect) * .45 for existing in native_lines):
            continue
        text = _clean(line["text"])
        # A clean native running title may supply an exact whitespace-only
        # correction for an outlined title (e.g. two proper names fused by OCR).
        # Never substitute different letters or guess a word from a dictionary.
        compact = re.sub(r"\s+", "", text).casefold()
        if len(compact) >= 12:
            for existing in native_lines:
                original = existing["text"]
                positions = [i for i, char in enumerate(original) if not char.isspace()]
                native_compact = "".join(original[i] for i in positions).casefold()
                offset = native_compact.find(compact)
                if offset >= 0 and offset + len(compact) <= len(positions):
                    left, right = positions[offset], positions[offset + len(compact) - 1] + 1
                    if (left == 0 or not original[left - 1].isalnum()) and (right == len(original) or not original[right].isalnum()):
                        text = original[left:right]
                        break
        merged.append({"text": text, "runs": [{"text": text, "bold": False, "italic": False}],
                       "bbox": tuple(line["bbox"]), "size": line["size"], "block": 100000 + index,
                       "line": 0, "dir": tuple(line.get("dir", (1, 0))), "_ocr": True,
                       "_source_bbox": line.get("_source_bbox", line["bbox"]), "_scan_cleanup": line.get("_scan_cleanup", False),
                       "_logical": line.get("_logical", False), "_rtl_model": line.get("_rtl_model")})
    return sorted(merged, key=lambda line: (round(line["bbox"][1], 1), line["bbox"][0]))


def _margin_position(line: dict, height: float) -> float:
    return round((line["bbox"][1] + line["bbox"][3]) / (2 * height), 2)


def _verse_layout(lines: list[dict], width: float) -> bool:
    """Recognize centered stanzas, avoiding left-aligned prose and dialogue.

    Four or more nearby lines must have a stable center but differing lengths.
    A single centered heading and a justified paragraph do not meet that test.
    Left-aligned poetry is only inferred when an explicit poem/song label exists.
    """
    groups: list[list[dict]] = []
    candidates = [line for line in lines if 4 < len(line["text"]) <= 110 and line["bbox"][2] - line["bbox"][0] < width * .8]
    for line in candidates:
        center = (line["bbox"][0] + line["bbox"][2]) / 2
        for group in groups:
            first = group[0]
            first_center = (first["bbox"][0] + first["bbox"][2]) / 2
            if abs(center - first_center) < max(2, first["size"] * .25) and abs(line["size"] - first["size"]) < first["size"] * .15:
                group.append(line)
                break
        else:
            groups.append([line])
    for group in groups:
        ordered = sorted(group, key=lambda item: item["bbox"][1])
        for offset in range(len(ordered) - 3):
            stanza = ordered[offset:offset + 4]
            size = stanza[0]["size"]
            # Justified prose with one inset quotation and alternating hanging
            # indents can share a center. They do not have a stanza's ragged edges.
            lefts = sorted(item["bbox"][0] for item in stanza)
            if (sum(b - a > size * .4 for a, b in zip(lefts, lefts[1:])) >= 2
                and all(0 < b["bbox"][1] - a["bbox"][1] < size * 2.7 for a, b in zip(stanza, stanza[1:]))
                and max(item["bbox"][0] for item in stanza) - min(item["bbox"][0] for item in stanza) > max(7, size * .9)):
                return True
    labelled = any(re.fullmatch(r"(?:a\s+)?(?:poem|poetry|verse|song|stanza)(?:\s+\d+)?", line["text"].strip(), re.I) for line in lines)
    return labelled and sum(4 < len(line["text"]) < 75 for line in lines) >= 5


def _render(page: Any, path: Path, max_side: int, clip: Optional[Any] = None) -> None:
    # Avoid enormous bitmaps for oversized pages and never upscale tiny pages excessively.
    bounds = fitz.Rect(clip) if clip else page.rect
    scale = min(3.0, max_side / max(bounds.width, bounds.height, 1))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, colorspace=fitz.csRGB, alpha=False)
    pix.save(str(path), jpg_quality=94 if max_side > 1000 else 88)


def _illustrated_sheet(preview: Path, drawings: list, page_image: bool, text: str) -> bool:
    """Recognize page-filling art before spending an OCR pass on speech bubbles.

    Text scans contain many thin lines with pale gaps. Panels tend to have long
    rules enclosing large areas of tone or ink. Also accept dense paintings or
    full-bleed illustrations, but never rely on a file name or PDF keywords.
    """
    if (not page_image and len(drawings) < 6) or len(text) > 550:
        return False
    with Image.open(preview) as source:
        gray = source.convert("L")
    # Measure the proportion of dark pixels per row before resizing. A thin
    # panel border may disappear if the source is downsampled first.
    dark = gray.point([255 if i < 120 else 0 for i in range(256)])
    rows = dark.resize((1, gray.height), Image.Resampling.BOX).tobytes()
    borders = []
    for row, ink in enumerate(rows):
        if ink > 155 and (not borders or row - borders[-1] > gray.height * .11):
            borders.append(row)
    tiles = dark.resize((12, 16), Image.Resampling.BOX).tobytes()
    filled = sum(ink > 90 for ink in tiles)
    panel_grid = (len(borders) >= 3 and borders[-1] - borders[0] > gray.height * .55
                  and filled >= 12 and sum(ink >= 12 for ink in tiles) >= 65)
    # A dark flat background or a tinted scan alone is insufficient evidence.
    dense_art = (filled >= 50 and sum(ink < 25 for ink in tiles) >= 6
                 and sum(ink >= 12 for ink in tiles) >= 100)
    return panel_grid or dense_art


def _column_layout(lines: list[dict], width: float) -> Optional[tuple[float, float]]:
    middle = width / 2
    left = [l for l in lines if l["bbox"][2] < middle + width * .015 and len(l["text"]) > 12]
    right = [l for l in lines if l["bbox"][0] > middle - width * .015 and len(l["text"]) > 12]
    if len(left) < 4 or len(right) < 4:
        return None
    left_end = max(l["bbox"][2] for l in left)
    right_start = min(l["bbox"][0] for l in right)
    if right_start - left_end < width * .025:
        return None
    top = max(min(l["bbox"][1] for l in left), min(l["bbox"][1] for l in right))
    bottom = min(max(l["bbox"][3] for l in left), max(l["bbox"][3] for l in right))
    if bottom - top < 50:
        return None
    return ((left_end + right_start) / 2, top)


def _ordered_lines(lines: list[dict], columns: Optional[tuple[float, float]]) -> list[dict]:
    if not columns:
        ordered = sorted(lines, key=lambda line: (round(line["bbox"][1], 1), line["bbox"][0]))
        groups: dict[int, list[dict]] = collections.defaultdict(list)
        for line in lines:
            groups[line["block"]].append(line)
        labelled_rows = {}
        for block_no, group in groups.items():
            # In a labelled row (date + description), PDF block order keeps a
            # multi-line date together. Sorting each line by y interleaves it
            # into the description and changes the reading order.
            if any(len(left["text"]) <= 32 and len(right["text"]) > 20
                   and left["bbox"][2] + 8 < right["bbox"][0]
                   and abs(left["bbox"][1] - right["bbox"][1]) < 2
                   for left in group for right in group):
                labelled_rows[block_no] = sorted(group, key=lambda line: line["line"])
        for left_no, left in groups.items():
            if not left or max(len(line["text"]) for line in left) > 32:
                continue
            for right_no, right in groups.items():
                if (left_no != right_no and right and max(len(line["text"]) for line in right) > 20
                    and max(line["bbox"][2] for line in left) + 8 < min(line["bbox"][0] for line in right)
                    and abs(min(line["bbox"][1] for line in left) - min(line["bbox"][1] for line in right)) < 2):
                    bundle = sorted(left, key=lambda line: line["line"]) + sorted(right, key=lambda line: line["line"])
                    labelled_rows[left_no] = bundle
                    labelled_rows[right_no] = bundle
                    break
        result = []
        emitted = set()
        for line in ordered:
            if line["block"] not in labelled_rows:
                result.append(line)
            elif line["block"] not in emitted:
                result.extend(labelled_rows[line["block"]])
                emitted.update(item["block"] for item in labelled_rows[line["block"]])
        return result
    middle, top = columns
    # Wide headings above the columns precede both; wide material below follows.
    column_lines = [l for l in lines if l["bbox"][2] <= middle or l["bbox"][0] >= middle]
    bottom = max((l["bbox"][3] for l in column_lines), default=top)
    def key(line: dict) -> tuple:
        x0, y0, x1, y1 = line["bbox"]
        if y1 <= top + 2 and x0 < middle < x1:
            section = 0
        elif x1 <= middle:
            section = 1
        elif x0 >= middle:
            section = 2
        else:
            section = 3 if y0 >= bottom - 2 else 0
        return section, y0, x0
    return sorted(lines, key=key)


def _verified_native_wrap(previous, following, measure):
    """Require a full, unfinished line and a same-script continuation."""
    rtl = bool(previous.get("_logical"))
    if (rtl != bool(following.get("_logical"))
            or re.search(r"""[.!?؟۔:;؛…]["'”’»)]?$""", previous["text"])
            or not following["text"][0].isalpha()):
        return False
    a, b = previous["bbox"], following["bbox"]
    size = max(previous["size"], following["size"])
    margin = 2 if rtl else 0
    if (abs(a[margin] - b[margin]) > size * .25
            or abs(previous["size"] - following["size"]) > size * .08
            or not size <= _line_distance(previous, following) <= size * 1.9
            or not -.3 * size <= b[1] - a[3] < .5 * size
            or a[2] - a[0] < max(size * (10 if rtl else 14), measure * .85)):
        return False
    # MuPDF often puts shaped Arabic lines in distinct blocks. Both rows
    # have independently passed the glyph check. Latin rows need the same
    # paragraph block and a lower-case continuation in source line order.
    return rtl or (previous["block"] == following["block"] and following["line"] == previous["line"] + 1
                   and following["text"][0].islower())


def _separate_native_scripts(page: Any, rows: list[dict]) -> bool:
    """Allow separated Latin and verified Arabic-script paragraphs on native pages."""
    if (page.rotation or any(row.get("_ocr") or row.get("_rtl_model") or row.get("_logical") is False
                             or row["dir"][0] < .99 or abs(row["dir"][1]) > .01 for row in rows)):
        return False
    latin, arabic = [], []
    for row in rows:
        letters = [c for c in row["text"] if c.isalpha()]
        if len(letters) < 3 or any(run.get("superscript") for run in row["runs"]):
            return False
        if row.get("_logical"):
            # The glyph validator already reconstructed inline digits and
            # labels. A Latin-led mixed row needs a different proof of order.
            if not ARABIC.fullmatch(letters[0]):
                return False
            arabic.append(row)
        else:
            if not all("LATIN" in unicodedata.name(c, "") for c in letters):
                return False
            latin.append(row)
    if not latin or not arabic:
        return False
    # A change of script always needs a paragraph gap. Within a paragraph
    # measure a full line against other lines in the same writing direction.
    latin_width = max(r["bbox"][2] - r["bbox"][0] for r in latin)
    arabic_width = max(r["bbox"][2] - r["bbox"][0] for r in arabic)
    for a, b in zip(rows, rows[1:]):
        if b["bbox"][1] - a["bbox"][3] >= .75 * max(a["size"], b["size"]):
            continue
        if not _verified_native_wrap(a, b, arabic_width if a.get("_logical") else latin_width):
            return False
    # Staggered labels across columns can also have different baselines.
    left = max(min(r["bbox"][0] for r in group) for group in (latin, arabic))
    right = min(max(r["bbox"][2] for r in group) for group in (latin, arabic))
    if (right - left < min(r["size"] for r in rows) or page.get_drawings() or page.get_image_info()
            or page.get_links() or page.first_annot or page.first_widget):
        return False
    # Unknown PDF glyphs can appear as Latin letters with the default flags.
    raw = page.get_text(flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_CID_FOR_UNKNOWN_UNICODE)
    return not any(c == "\ufffd" or unicodedata.category(c) in {"Cf", "Co"} for c in raw)


def _complex_reasons(page: Any, lines: list[dict], columns: Optional[tuple[float, float]], recognized_vectors: bool = False,
                     retained_artwork: Optional[list] = None) -> list[str]:
    reasons = []
    if any(abs(l["dir"][1]) > .1 for l in lines):
        reasons.append("rotated or vertical text")
    if _verse_layout(lines, page.rect.width):
        reasons.append("verse or centered stanza layout")
    text = " ".join(l["text"] for l in lines)
    if (any(line.get("_rtl_model") for line in lines)
            or any(unicodedata.bidirectional(char) in ("R", "AL") for char in text)):
        rows = sorted(lines, key=lambda l: l["bbox"][1])
        # Isolated table cells or columns can share a baseline even when
        # there are too few rows for the regular column detector.
        parallel = any(b["bbox"][1] - a["bbox"][1] < min(a["size"], b["size"]) * .35
                       for a, b in zip(rows, rows[1:]))
        if (columns or parallel or (not all(line.get("_logical") for line in lines)
                                    and not _separate_native_scripts(page, rows))):
            reasons.append("right-to-left text requiring reading-order review")
    if text.count("\ufffd") > max(2, len(text) * .01):
        reasons.append("unreliable character encoding")
    math_symbols = sum(text.count(c) for c in "∫∑∏√≠≈≤≥∂∞∇∈⊂∪∩")
    if math_symbols >= 3:
        reasons.append("mathematical notation")
    drawings = _content_drawings(page, lines if recognized_vectors else None)
    if retained_artwork:
        drawings = [drawing for drawing in drawings if not any(rect.contains(fitz.Rect(drawing["rect"])) for rect in retained_artwork)]
    substantial = [d for d in drawings if fitz.Rect(d["rect"]).width > 12 or fitz.Rect(d["rect"]).height > 12]
    large_art = [d for d in substantial if fitz.Rect(d["rect"]).width > 35 and fitz.Rect(d["rect"]).height > 35
                 and _area(page.rect) * .015 < _area(fitz.Rect(d["rect"])) < _area(page.rect) * .80]
    if large_art:
        reasons.append("vector illustration")
    if len(substantial) >= 12:
        reasons.append("vector artwork or a ruled table")
    # Tables with only a few rules are still significant. Detection is conservative.
    rules = sum(1 for d in substantial for item in d.get("items", []) if item[0] in ("l", "re"))
    if 4 <= rules and len(substantial) < 12:
        try:
            if page.find_tables().tables:
                reasons.append("tabular data")
        except Exception:
            reasons.append("drawing layout requiring review")
    if columns:
        middle, top = columns
        crossing = [l for l in lines if l["bbox"][0] < middle - 15 and l["bbox"][2] > middle + 15 and l["bbox"][1] > top + 25]
        if crossing:
            reasons.append("interleaved columns")
    # Heavy fragmentation is common in equations, borderless tables, and positioned labels.
    small = [l for l in lines if len(l["text"].strip()) <= 12]
    if len(lines) >= 18 and len(small) / len(lines) > .65:
        reasons.append("fragmented layout")
    return list(dict.fromkeys(reasons))


def _scan_has_artwork(page: Any, lines: list[dict]) -> bool:
    """Check for substantial dark content outside OCR text boxes.

    This is a preservation heuristic, not an assertion that a scan has no art.
    Color and low-contrast illustrations can evade it; OCR review remains required.
    """
    scale = 800 / max(page.rect.width, page.rect.height, 1)
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    original_ink = sum(image.histogram()[:150])
    if original_ink == 0:
        return False
    draw = ImageDraw.Draw(image)
    border = max(2, int(min(pix.width, pix.height) * .025))
    draw.rectangle((0, 0, pix.width, border), fill=255)
    draw.rectangle((0, pix.height - border, pix.width, pix.height), fill=255)
    draw.rectangle((0, 0, border, pix.height), fill=255)
    draw.rectangle((pix.width - border, 0, pix.width, pix.height), fill=255)
    for line in lines:
        x0, y0, x1, y1 = line.get("_source_bbox", line["bbox"])
        draw.rectangle((max(0, x0 * scale - 2), max(0, y0 * scale - 2), x1 * scale + 2, y1 * scale + 2), fill=255)
    remaining = sum(image.histogram()[:150])
    return remaining > pix.width * pix.height * .012 and remaining > original_ink * .22


def _line_distance(a, b):
    # OCR boxes follow the ink, so vowel marks change both their height and
    # the blank space between them. Their centers are much more consistent.
    return (sum(b["bbox"][1::2]) - sum(a["bbox"][1::2])) / 2


def _rtl_paragraph_spacing(body, size):
    """Find two recurring spacings for wraps and paragraph breaks, if present."""
    distances = sorted(_line_distance(a, b) for a, b in zip(body, body[1:])
                       if abs(a["bbox"][2] - b["bbox"][2]) < size * .35)
    distances = [d for d in distances if size * .8 <= d <= size * 3.2]
    if len(distances) < 4:
        return None
    # At least two examples on each side avoid treating a lone heading or
    # an unusually tall line as evidence for paragraph spacing.
    lo, hi = max(zip(distances[1:-2], distances[2:-1]), key=lambda pair: pair[1] - pair[0])
    if hi - lo >= size * .35 and lo <= size * 2.1:
        return (lo + hi) / 2
    return None


def _native_prose_wraps(lines, size, images):
    """Find full lines with the same spacing as confirmed mid-sentence wraps."""
    body = {i: line["bbox"] for i, line in enumerate(lines)
            if abs(line["size"] - size) <= size * .12 and not line.get("_ocr")
            and not line.get("_logical") and not ARABIC.search(line["text"])
            and line.get("dir", (1, 0))[0] > .99}
    if len(body) < 3:
        return set()
    left = min(box[0] for box in body.values())
    right = max(box[2] for box in body.values())
    margins = {}
    # An illustration can change the available measure for several rows. Only
    # accept a displaced margin alongside the art, never across it or below it.
    for image in images:
        rect = fitz.Rect(image["bbox"])
        if rect.width < size * 3 or rect.height < size * 2:
            continue
        beside = [i for i, box in body.items() if rect.y0 <= (box[1] + box[3]) / 2 <= rect.y1]
        if len(beside) < 2:
            continue
        start = min(body[i][0] for i in beside)
        end = max(body[i][2] for i in beside)
        if rect.x0 <= left + size * 2 and 0 <= start - rect.x1 <= size * 2.5:
            margins.update(dict.fromkeys(beside, (start, right)))
        elif rect.x1 >= right - size * 2 and 0 <= rect.x0 - end <= size * 3.5:
            margins.update(dict.fromkeys(beside, (left, end)))

    candidates = {}
    distances = []
    for i, box in body.items():
        if i - 1 not in body:
            continue
        prev = body[i - 1]
        start, end = margins.get(i - 1, (left, right))
        next_start, _ = margins.get(i, (left, right))
        if abs(prev[0] - start) > size * .35 or abs(box[0] - next_start) > size * .35:
            continue
        if prev[2] - prev[0] < max(size * 14, (end - start) * .9):
            continue
        a, b = lines[i - 1], lines[i]
        distance = _line_distance(a, b)
        if not size * .9 <= distance <= size * 1.9 or abs(a["size"] - b["size"]) > size * .08:
            continue
        if any(re.match(r"^(?:\d+[.)]\s|(?:plate|photo(?:graph)?|fig(?:ure)?\.?|illustration)\s*\d+\b)",
                        line["text"], re.I) for line in (a, b)):
            continue
        if not re.search(r"""[.!?]["'”’»)]?$""", a["text"]):
            distances.append(distance)
        if not b["text"].startswith(("‘", "“", "«", '"', "'")):
            candidates[i] = distance
    # A full stop alone does not end a paragraph. Require repeated line spacing
    # from this page, so isolated lines and wider paragraph gaps stay separate.
    if len(distances) < 2:
        return set()
    middle = sorted(distances)[len(distances) // 2]
    return {i for i, d in candidates.items() if abs(d - middle) <= size * .15}


def _paragraphs(lines: list[dict], page_no: int, body_size: float, settings: dict,
                columns: Optional[tuple[float, float]] = None, images=()) -> list[dict]:
    blocks = []
    previous = None
    body_lines = [line for line in lines if line["size"] < body_size * 1.2]
    ocr_width = max((line["bbox"][2] - line["bbox"][0] for line in body_lines if line.get("_ocr")), default=0)
    rtl_body = [line for line in body_lines if line.get("_logical") and line["size"] >= body_size * .7]
    rtl_width = max((line["bbox"][2] - line["bbox"][0] for line in rtl_body), default=0)
    rtl_spacing = _rtl_paragraph_spacing(rtl_body, body_size) if not columns else None
    prose_wraps = _native_prose_wraps(lines, body_size, images) if not columns else set()
    def body_margin(line: dict, rtl: bool) -> float:
        region = body_lines
        if columns:
            middle = columns[0]
            region = [candidate for candidate in body_lines if (candidate["bbox"][0] >= middle) == (line["bbox"][0] >= middle)]
        if rtl:
            return max((candidate["bbox"][2] for candidate in region), default=line["bbox"][2])
        return min((candidate["bbox"][0] for candidate in region), default=line["bbox"][0])
    for index, line in enumerate(lines):
        text = line["text"].strip()
        line_runs = [dict(run) for run in line["runs"]]
        words = len(text.split())
        is_chapter = bool(CHAPTER_RE.match(text)) and words <= 16 and len(text) < 130 and line["size"] >= body_size * 1.18
        large = line["size"] >= body_size * 1.24 and words <= 20 and len(text) < 160
        bold = sum(len(r["text"]) for r in line["runs"] if r.get("bold")) > len(text) * .8
        appendix = bold and (re.fullmatch(r"appendix\s+(?:\d+[a-z]?|[a-z]|[ivxlcdm]+)", text, re.I)
                             or (previous and previous["block"] == line["block"] and blocks
                                 and blocks[-1]["type"] == "heading" and blocks[-1]["text"].lower().startswith("appendix ")))
        subhead = line.get("_scan_subheading") or line.get("_list_heading") or line.get("_opening_subhead")
        heading = (subhead or large or is_chapter or appendix
                   or (bold and words <= 10 and line["size"] >= body_size * 1.04))
        kind = "heading" if heading else "list-item" if BULLET_RE.match(text) else "paragraph"
        if line.get("_drawn_bullet"):
            kind = "list-item"
        elif kind == "list-item":
            marker = BULLET_RE.match(text)
            remove = marker.end()
            text = text[remove:]
            while line_runs and remove:
                count = min(remove, len(line_runs[0]["text"]))
                line_runs[0]["text"] = line_runs[0]["text"][count:]
                remove -= count
                if not line_runs[0]["text"]:
                    line_runs.pop(0)
        level = 1 if not subhead and (is_chapter or line["size"] >= body_size * 1.5) else 2
        if columns and heading and not is_chapter and previous is not None:
            middle, top = columns
            x0, y0, x1, _ = line["bbox"]
            # Display type confined to one article is not a book chapter.
            if y0 >= top and (x1 <= middle or x0 >= middle):
                level = 2
        if previous is not None and blocks and kind == "heading" and blocks[-1]["type"] == "heading":
            gap = line["bbox"][1] - previous["bbox"][3]
            center = (line["bbox"][0] + line["bbox"][2]) / 2
            previous_center = (previous["bbox"][0] + previous["bbox"][2]) / 2
            aligned = abs(line["bbox"][0] - previous["bbox"][0]) < 12 or abs(center - previous_center) < 12
            if (aligned and -.4 * line["size"] <= gap < line["size"] * .75
                and abs(line["size"] - previous["size"]) < line["size"] * .16
                and len(blocks[-1]["text"]) + len(text) < 250):
                blocks[-1]["runs"] = _join_runs(blocks[-1]["runs"], line_runs, False)
                blocks[-1]["text"] = _text(blocks[-1]["runs"])
                blocks[-1]["_bottom"] = line["bbox"][3]
                previous = line
                continue
        paragraph_break = True
        if previous is not None and blocks:
            gap = line["bbox"][1] - previous["bbox"][3]
            rtl = bool(ARABIC.search(text) and ARABIC.search(previous["text"]))
            indentation = (previous["bbox"][2] - line["bbox"][2] if rtl
                           else line["bbox"][0] - previous["bbox"][0])
            same_column = abs(indentation) < body_size * 3
            same_block = line["block"] == previous["block"]
            ends_sentence = bool(re.search(r"[.!?؟۔][\"'”’»)]?$", previous["text"]))
            close_blocks = (0 <= gap < body_size * .6 and abs(line["size"] - previous["size"]) < body_size * .2
                            and (not ends_sentence or text[:1].islower()))
            # OCR has no original paragraph IDs and its boxes hug the ink.
            # Allow wider line spacing for aligned, full-length prose only.
            prior_width = previous["bbox"][2] - previous["bbox"][0]
            aligned_rtl = (rtl and not columns and previous.get("_logical") and line.get("_logical")
                           and abs(indentation) < body_size * .35)
            # Prefer the page's own line spacing to punctuation or the height
            # of an individual ink box. Without it, require close native rows.
            rtl_wrap = (aligned_rtl and not previous.get("_ocr") and not line.get("_ocr")
                        and -.4 * body_size <= gap < body_size * .55
                        and abs(line["size"] - previous["size"]) < body_size * .15
                        and prior_width >= max(10 * body_size, rtl_width * (.95 if ends_sentence else .8)))
            short_rtl_tail = (rtl and not ends_sentence and line["bbox"][2] - line["bbox"][0] < ocr_width * .45
                              and .5 * previous["size"] <= line["size"] < previous["size"])
            # Deskewing can inflate ink boxes just enough to close a real
            # paragraph gap. In the absence of recurring RTL line spacing,
            # require a tighter fit across a complete OCR sentence.
            gap_limit = .65 if rtl and ends_sentence else .92
            if (aligned_rtl and ends_sentence and not rtl_spacing
                    and previous.get("_scan_cleanup") and line.get("_scan_cleanup")):
                gap_limit = .55
            ocr_wrap = (not columns and previous.get("_ocr") and line.get("_ocr")
                        and 0 <= gap < body_size * gap_limit
                        and abs(indentation) < body_size * .35
                        and (short_rtl_tail or abs(line["size"] - previous["size"]) < body_size * .15)
                        and prior_width >= max((10 if rtl else 18) * body_size, ocr_width * .8)
                        and (not ends_sentence or text[:1].islower() or prior_width >= ocr_width * .95))
            # Within the same text block, an indented first line or larger gap signals a paragraph.
            inset = body_margin(line, rtl) - line["bbox"][2] if rtl else line["bbox"][0] - body_margin(line, rtl)
            indented_start = (indentation > body_size * .75 or inset > body_size * .75) and ends_sentence
            new_speaker = text.startswith(("‘", "“", "«", '"', "'")) and ends_sentence and previous["text"].endswith(("’", "”", "»", '"', "'"))
            bullet_wrap = (blocks[-1]["type"] == "list-item" and same_block
                           and (line["bbox"][0] > blocks[-1]["_left"] + body_size * .5
                                or abs(line["bbox"][0] - blocks[-1]["_left"]) < body_size * .2))
            adjacent = ((same_block or close_blocks) and gap < max(5, body_size * .65)) or ocr_wrap or rtl_wrap
            if (aligned_rtl and rtl_spacing and min(previous["size"], line["size"]) >= body_size * .7
                    and max(previous["size"], line["size"]) < body_size * 1.2):
                adjacent = (_line_distance(previous, line) < rtl_spacing
                            and (adjacent or prior_width >= max(10 * body_size, rtl_width * .8)))
            continuation = ((adjacent and same_column and not indented_start) or index in prose_wraps
                            or line.get("_prose_wrap") or (same_block and same_column and text[:1].islower()
                            and previous["text"].endswith((". . .", "…")) and 0 <= gap < body_size * .5))
            paragraph_break = not (continuation and kind == "paragraph"
                                   and (blocks[-1]["type"] == "paragraph" or bullet_wrap)
                                   and not new_speaker and not line.get("_speaker_start"))
        if not paragraph_break:
            blocks[-1]["runs"] = _continued_runs(blocks[-1]["runs"], line_runs, settings, previous)
            blocks[-1]["text"] = _text(blocks[-1]["runs"])
            blocks[-1]["_bottom"] = line["bbox"][3]
        else:
            block = {"id": "", "type": kind, "text": text, "runs": line_runs, "source_page": page_no,
                     "_top": line["bbox"][1], "_bottom": line["bbox"][3], "_left": line["bbox"][0], "_size": line["size"]}
            if kind == "heading":
                block["level"] = level
            if line.get("_logical") and not line.get("_ocr"):
                block["_right"] = line["bbox"][2]
            blocks.append(block)
        blocks[-1]["_soft"] = line.get("_soft", False)
        if "_right" in blocks[-1]:
            blocks[-1]["_rtl_full"] = (not columns and line.get("_logical")
                                       and line["bbox"][2] - line["bbox"][0] >= max(10 * body_size, .85 * rtl_width))
        previous = line
    return blocks


def _image_block(src: str, page: int, alt: str, top: float = 0) -> dict:
    return {"id": "", "type": "image", "text": "", "source_page": page, "src": src, "alt": alt,
            "_top": top, "_bottom": top, "_left": 0}


def _group_runs(lines, settings):
    runs = []
    previous = {}
    for line in lines:
        runs = _continued_runs(runs, line["runs"], settings, previous)
        previous = line
    return runs


def _band_blocks(page, band, layout, body_size, settings):
    """Only publish a region when its order and its text are accounted for."""
    if not table_layout.clear_order(band, layout):
        return None
    ordered = _ordered_lines(band, layout)
    if quality.order(band, ordered) is not ordered:
        return None
    simple = _paragraphs(ordered, page.number + 1, body_size, settings, layout)
    formatted = refine_structured_blocks(simple, ordered, page.rect.width, body_size, settings, layout)
    blocks, fallback = quality.check_prose(ordered, simple, formatted)
    return None if fallback == "source" else blocks


def _section_blocks(page, lines, sections, body_size, settings):
    """Check that the regions own every line once, then reflow them independently."""
    if not sections or page.get_links() or page.first_annot or page.first_widget:
        return None
    included = [row for rows, _ in sections for row in rows]
    if quality.order(lines, included) is not included:
        return None
    blocks = []
    for rows, layout in sections:
        band = _band_blocks(page, rows, layout, body_size, settings)
        if not band:
            return None
        if blocks and layout:
            if band[0]["type"] != "heading":
                return None
            band[0]["level"] = 2
        blocks.extend(band)
    return blocks


def _table_blocks(page, lines, body_size, settings, assets):
    """Validate each text band separately before saving the intervening grid."""
    table = table_layout.identify(page, lines, body_size)
    if not table:
        return None
    page_no = page.number + 1
    regions = []
    columns = None
    for band in (table.before, table.after):
        layout = _column_layout(band, page.rect.width)
        columns = columns or layout
        if _complex_reasons(page, band, layout, retained_artwork=[table.clip]):
            return None
        blocks = _band_blocks(page, band, layout, body_size, settings)
        if blocks is None:
            return None
        regions.append(blocks)

    src = f"table-{page_no}.png"
    _render(page, assets / src, 1800, table.clip)
    figure = _image_block(src, page_no, table.alt, table.clip.y0)
    figure.update(text=table.caption["text"], runs=table.caption["runs"])
    return [*regions[0], figure, *regions[1]], columns


def _photo_blocks(photos, page, number, assets, settings):
    result = []
    for i, (rect, angle, caption) in enumerate(photos, 1):
        runs = _group_runs(caption, settings)
        if settings.get("include_images", True):
            src = f"image-{number}-{i}.jpg"
            scale = min(3.0, 1600 / max(rect.width, rect.height))
            matrix = fitz.Matrix(scale, scale).prerotate(angle)
            page.get_pixmap(matrix=matrix, clip=rect, colorspace=fitz.csRGB, alpha=False).save(str(assets / src), jpg_quality=90)
            block = _image_block(src, number, f"Illustration from source page {number}", rect.y0)
        else:
            block = {"type": "paragraph", "source_page": number, "_structured": True}
        block.update(text=_text(runs), runs=runs)
        result.append(block)
    return result


def _chapter_notes(notes, blocks, page_no, settings):
    result = []
    for number, lines in notes:
        # Zero is reserved for a single matched, unnumbered scan note.
        note_id = f"note-{page_no}-{0 if number == '*' else number}"
        runs = _group_runs(lines, settings)
        for block in blocks:
            for run in block.get("runs", []):
                if run.get("superscript") and run["text"] == number:
                    run["note_id"] = note_id
        result.append({"id": note_id, "type": "footnote", "text": _text(runs), "runs": runs,
                       "source_page": page_no, "_soft": lines[-1].get("_soft", False)})
    return result


def extract_document(pdf_path: str, assets_dir: str, settings: dict, progress_path: Optional[str] = None, source_name: Optional[str] = None, *, known_metadata=None) -> dict:
    assets = Path(assets_dir)
    assets.mkdir(parents=True, exist_ok=True)
    mode = settings.get("mode", "auto")
    if mode not in ("auto", "reflow", "facsimile"):
        raise ValueError("Choose automatic, reflow, or preserve-layout conversion.")
    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        raise ValueError("This file could not be opened as a PDF. Check that it is a complete, valid PDF.") from exc
    try:
        if not doc.is_pdf:
            raise ValueError("Only PDF documents can be imported.")
        if doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get("encryption"):
            raise ValueError("This PDF is encrypted or password-protected. Export an unprotected copy from its authorized source first.")
        if not 0 < len(doc) <= MAX_PAGES:
            raise ValueError(f"Use a PDF with 1–{MAX_PAGES} pages. Split larger books before importing.")
        start = int(settings.get("start_page", 1))
        end = int(settings.get("end_page") or len(doc))
        if not 1 <= start <= end <= len(doc):
            raise ValueError(f"Page range must be between 1 and {len(doc)}, with the start no later than the end.")
        selected = list(range(start - 1, end))
        warnings: dict[str, dict] = {}
        def warn(code: str, message: str, page: Optional[int] = None, severity: str = "warning") -> None:
            item = warnings.setdefault(code, {"code": code, "message": message, "pages": [], "severity": severity})
            if page is not None and page not in item["pages"]:
                item["pages"].append(page)

        metadata = doc.metadata or {}
        from backend.metadata import detect_document_metadata
        if known_metadata is None:
            _progress(progress_path, 3, "Looking for the title and author")
            metadata_detection = detect_document_metadata(doc, settings, source_name or Path(pdf_path).name,
                                                          progress_path=progress_path, progress_range=(3, 5))
        else:
            # A page retry must not rescan the rest of the book for metadata.
            metadata_detection = {k: {"value": known_metadata.get(k, "")} for k in ("title", "author")}
        result_metadata = {"title": metadata_detection["title"]["value"],
                           "author": metadata_detection["author"]["value"], "language": "en",
                           "description": _clean(metadata.get("subject") or "")}
        try:
            kind, language = doc.xref_get_key(doc.pdf_catalog(), "Lang")
            if kind == "string" and re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language):
                result_metadata["language"] = language
        except Exception:
            pass
        if start != 1 or end != len(doc):
            warn("page_range", f"Only source pages {start}–{end} are included in this edition.", severity="info")
        tessdata = ocr_directory()
        languages = resolve_ocr_language(settings.get("ocr_language", "auto"))
        scan_language = scan_text.scan_language(doc, selected, settings, languages)
        cover_page = settings.get("cover_page", 1)
        if cover_page is not None:
            if not 1 <= int(cover_page) <= len(doc):
                raise ValueError(f"Cover page must be between 1 and {len(doc)}.")
            _render(doc[int(cover_page) - 1], assets / "cover.jpg", 1800)

        # First pass retains text geometry only; embedded raster bytes stay on disk/in the PDF.
        pages = []
        font_counts: collections.Counter = collections.Counter()
        margin_pages: dict[tuple, set] = collections.defaultdict(set)
        folio_progressions: dict[tuple, set] = collections.defaultdict(set)
        ocr_pages = 0
        text_flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
        for index, page_index in enumerate(selected):
            page = doc[page_index]
            page_no = page_index + 1
            _progress(progress_path, 5 + int(index / len(selected) * 42), f"Reading page {index + 1} of {len(selected)}")
            _render(page, assets / f"source-{page_no}.jpg", 1000)
            lines = _native_lines(page, text_flags)
            native_text = " ".join(l["text"] for l in lines)
            core_native = " ".join(l["text"] for l in lines if _core_text(l, page))
            image_infos = page.get_image_info()
            image_area = sum(_area(fitz.Rect(i["bbox"]) & page.rect) for i in image_infos)
            has_page_image = any(_area(fitz.Rect(i["bbox"])) > _area(page.rect) * .5 for i in image_infos) or image_area > _area(page.rect) * .7
            body_drawings = _content_drawings(page)
            # Some print PDFs already carry an invisible text layer over the
            # vector outlines. Its real words are preferable to a second OCR pass.
            layered = False
            if body_drawings and core_native and len(native_text) < 600 and not image_infos:
                traces = page.get_texttrace()
                layered = bool(traces) and all(span["type"] == 3 for span in traces)
            masked = (not image_infos and settings.get("remove_headers", True) and mode != "facsimile"
                      and masked_blank(page, lines, body_drawings))
            if (scan_language and mode == "auto" and settings.get("remove_headers", True)
                    and has_page_image and not native_text.strip() and not body_drawings
                    and scan_text.white_sheet(page, assets / f"source-{page_no}.jpg")):
                masked = True
            if (mode == "auto" and not lines and not image_infos and len(selected) > 1
                    and settings.get("remove_headers", True) and body_drawings
                    and page_layout.empty_frame(page, page.get_drawings())):
                masked = True
            bullets = page_layout.list_candidates(lines, body_drawings) if not has_page_image else []
            photos = photo_captions(image_infos, lines, page.rect.width, page.rect.height)
            if photos:
                has_page_image = False
            illustrated = (mode == "auto" and not (photos or masked)
                           and _illustrated_sheet(assets / f"source-{page_no}.jpg", body_drawings,
                                                  has_page_image, native_text))
            outlined_text = (not (bullets and len(bullets) == len(body_drawings)) and not layered and not masked and not photos and len(core_native.strip()) < 80
                             and any(_area(d["rect"]) > 15 and not paper_mask(d) for d in body_drawings))
            needs_ocr = not illustrated and (has_page_image or outlined_text) and len(core_native.strip()) < 80
            unreadable = quality.uncertain_encoding(native_text)
            bad_encoding = unreadable or native_text.count("\ufffd") > max(2, len(native_text) * .01)
            did_ocr = False
            ocr_failed = False
            # A damaged search layer may appear to contain abundant text.
            # Check artwork against the original boxes before a retry can
            # mistake labels in a diagram for a page of prose.
            recover = bool(scan_language and has_page_image and not illustrated
                           and scan_text.eligible(page, native_text))
            keep_scan = bool(recover and mode == "auto" and (
                (index < 10 and scan_text.display_title(lines)) or _scan_has_artwork(page, lines)))
            should_ocr = (not masked and not keep_scan and mode != "facsimile"
                          and (recover or settings.get("ocr") == "always"
                               or (settings.get("ocr", "auto") == "auto" and (needs_ocr or bad_encoding))))
            renewed = False
            if should_ocr:
                if languages:
                    try:
                        _progress(progress_path, 5 + int(index / len(selected) * 42), f"Recognizing text on page {page_no}")
                        if recover:
                            fresh = scan_text.replacement(page, native_text, scan_language, text_flags, tessdata)
                            if fresh:
                                lines = fresh
                                renewed = True
                                warn("scan_layer_replaced", "The PDF's hidden text contained reading errors. Iqra recognized the printed words again on these pages.", page_no, "info")
                            elif mode == "auto":
                                keep_scan = True
                        else:
                            lines = _recognize_page(page, [] if bad_encoding or settings.get("ocr") == "always" else lines,
                                                    text_flags, languages, tessdata,
                                                    scan=has_page_image and not native_text.strip())
                        # Even explicit reflow needs the original when recognition
                        # returns no text for a sheet that had printed content.
                        if native_text.strip() and not any(line["text"].strip() for line in lines):
                            keep_scan = True
                        elif unreadable and not recover and mode == "auto" and (
                                sum(len(line["text"]) for line in lines) < len(core_native) * .55
                                or quality.uncertain_encoding(" ".join(line["text"] for line in lines))):
                            keep_scan = True
                        if any(line.get("_scan_cleanup") for line in lines):
                            warn("ocr_cleanup", "A temporary copy improved recognition by straightening, rotating or adjusting contrast. The source PDF is unchanged.", page_no, "info")
                        if not recover or renewed:
                            did_ocr = True
                            ocr_pages += 1
                            warn("ocr_review", "Text recognition (OCR) was used on these pages. Check the recognized text against the PDF; this is a review reminder, not a conversion error.", page_no)
                    except Exception:
                        ocr_failed = True
                        warn("ocr_failed", "Text recognition failed on these pages. Their original appearance is preserved so content is not silently discarded.", page_no)
                else:
                    ocr_failed = True
                    warn("ocr_unavailable", "The selected OCR language data is not installed. Unreadable pages are preserved as images; install the language data and reprocess for selectable text.", page_no)
            if unreadable and mode == "auto" and settings.get("ocr") == "off":
                keep_scan = True
                warn("ocr_disabled", "OCR is disabled. Pages with unreadable text are preserved as images.", page_no)
            if needs_ocr and settings.get("ocr") == "off" and mode != "facsimile":
                warn("ocr_disabled", "OCR is disabled. Scanned pages are preserved as images; their text cannot reflow.", page_no)
            for line in lines:
                if _core_text(line, page):
                    font_counts[round(line["size"] * 2) / 2] += len(line["text"])
                y0, y1 = line["bbox"][1], line["bbox"][3]
                region = _margin_region(line, page.rect.height, page.rect.width)
                if region and len(line["text"]) < 500:
                    margin_pages[(region, _margin_key(line["text"]), _margin_position(line, page.rect.height))].add(page_no)
                    # Equal-sized print folios can sit well inside the paper
                    # edge. Repeated positions plus a constant page offset are
                    # stronger evidence than font size alone. Keep year labels
                    # and other numbers outside the document's plausible range.
                    if region in ("top", "bottom") and re.fullmatch(r"\d{1,4}", line["text"].strip()):
                        number = int(line["text"].strip())
                        if 1 <= number <= len(doc):
                            folio_progressions[(region, _margin_position(line, page.rect.height), number - page_no)].add(page_no)
            pages.append({"number": page_no, "width": page.rect.width, "height": page.rect.height, "lines": lines,
                          "renewed": renewed, "keep_scan": keep_scan,
                          "masked": masked, "layered": layered, "illustrated": illustrated,
                          "photos": photos if not did_ocr else [], "bullets": bullets if not did_ocr else [],
                          "ocr": did_ocr, "ocr_failed": ocr_failed, "scan": needs_ocr, "page_image": has_page_image, "images": image_infos,
                          "contents_heading": any(CONTENTS_HEADING.fullmatch(line["text"].strip()) for line in lines),
                          "index_heading": any(re.fullmatch(r"index", line["text"].strip(), re.I) for line in lines)})
        # Keep spelling evidence local to this extraction, out of saved settings.
        if settings.get("dehyphenate", True) and mode != "facsimile":
            settings = dict(settings, _compounds=printed_compounds(pages, multipart=True))
        # Book direction follows the dominant script, not an isolated quotation
        # or an OCR option on a Latin book. Keep other explicit PDF languages.
        arabic = letters = jawi = 0
        for info in pages:
            for line in info["lines"]:
                value = line["text"]
                letters += sum(char.isalpha() for char in value)
                count = len(ARABIC.findall(value))
                arabic += count
                if line.get("_rtl_model") == "jawi" or re.search("[ڤڠڽݢڬۏ]", value):
                    jawi += count
        tag = result_metadata["language"].lower().split("-")[0]
        if arabic >= 3 and arabic * 2 > letters and tag in {"en", "und", "ms", "msa", "ar", "ara"}:
            if settings.get("ocr_language") == "jawi" or tag in {"ms", "msa"} or jawi * 2 > arabic:
                result_metadata["language"] = "ms-Arab"
            elif tag not in {"ar", "ara"}:
                result_metadata["language"] = "ar"
        body_size = font_counts.most_common(1)[0][0] if font_counts else 12
        # Running headings often change by chapter, so a percentage of the whole
        # book misses them. Require repeated text at the same vertical position.
        repeat_threshold = 3
        repeated = {key for key, numbers in margin_pages.items() if len(numbers) >= repeat_threshold}
        sequential_folios = {key for key, numbers in folio_progressions.items() if len(numbers) >= 3}
        for n in page_layout.mark_lists(pages):
            warn("lists_recovered", "Printed bullets and their wrapped lines were kept together as list items.", n, "info")
        outline: dict[int, str] = {}
        if settings.get("detect_chapters", True):
            toc = filter_page_bookmarks(doc.get_toc(), len(doc))
            # Use the shallowest outline level present, preserving the book's intended chapters.
            in_range = [item for item in toc if start <= item[2] <= end and item[1].strip()]
            level = min((item[0] for item in in_range), default=1)
            for item in in_range:
                if item[0] == level:
                    outline.setdefault(item[2], _clean(item[1]))
            if mode != "facsimile":
                nested = page_layout.nested_chapters(doc, pages, in_range, level, body_size)
                for n, title in nested.items():
                    if n not in outline:
                        outline[n] = title
                        warn("chapters_recovered", "Chapter titles were confirmed against the printed contents and PDF bookmarks.", n, "info")
        if settings.get("remove_headers", True):
            mark_scan_margins(pages)
            if mode != "facsimile":
                mark_numbered_margins(pages, body_size, metadata)
        scan_contents = {}
        if not outline and mode != "facsimile":
            scan_outline, scan_contents = scan_sections(doc, pages, body_size)
            if settings.get("detect_chapters", True):
                outline = scan_outline
                if outline and pages[0]["number"] == cover_page:
                    first = next((p for p in pages[1:] if not p["masked"]), None)
                    if first and first["number"] < min(outline):
                        outline[first["number"]] = "Front matter"
        chapters = []
        current = None
        preserved_pages = 0
        omitted = set()
        total_images = 0
        block_number = 0
        previous_page_last = None
        previous_contents = False
        previous_index = False
        for index, info in enumerate(pages):
            page_no = info["number"]
            page = doc[page_no - 1]
            _progress(progress_path, 49 + int(index / len(pages) * 43), f"Building reading order · page {page_no}")
            lines = []
            removed = False
            in_index = info["index_heading"] or (previous_index and page_no not in outline)
            # Marginal dialogue, captions and panel numbers are part of the
            # original picture, even when several sheets use a repeated label.
            original = mode == "facsimile" or info["illustrated"] or info["keep_scan"]
            unresolved_rotation = not original and _unresolved_rotation(page, info)
            for line in ([] if original else info["lines"]):
                if line.get("_scan_margin"):
                    removed = True
                    continue
                if line.get("_list_heading") or line.get("_drawn_bullet") or page_no in scan_contents or (info.get("scan_heading") and line["bbox"][3] <= info["scan_heading"][2]):
                    lines.append(line)
                    continue
                y0, y1 = line["bbox"][1], line["bbox"][3]
                region = _margin_region(line, info["height"], info["width"])
                page_number = region and bool(re.fullmatch(r"[\s–—\-]*(?:\d{1,4}|[ivxlcdm]{1,8})[\s–—\-]*", line["text"], re.I))
                # A large chapter opening near the page edge is content, even if
                # its digits normalize to the same key as other chapter openings.
                margin_sized = line["size"] <= body_size * 1.08
                near_edge = y1 < info["height"] * .10 or y0 > info["height"] * .90
                sequential_folio = bool(re.fullmatch(r"\d{1,4}", line["text"].strip()) and
                    (region, _margin_position(line, info["height"]), int(line["text"].strip()) - page_no) in sequential_folios)
                page_number = page_number and (near_edge or line["size"] < body_size * .98 or sequential_folio)
                # A contents folio or a wrapped index locator can share a
                # baseline with another entry near the bottom of the sheet.
                contents_margin = info["contents_heading"] or (previous_contents and page_no not in outline)
                running_title = (line.get("_numbered_margin") and not (contents_margin or in_index or page.rotation)
                                 and not any(fitz.Rect(link["from"]).intersects(line["bbox"]) for link in page.get_links()))
                if (region == "bottom" and not sequential_folio
                        and (contents_margin or (in_index and not near_edge))) and any(
                        other is not line and abs(other["bbox"][3] - y1) < body_size * .35
                        and (other["bbox"][2] < line["bbox"][0] or other["bbox"][0] > line["bbox"][2])
                        and re.fullmatch(r"(?:\d{1,4}|[ivxlcdm]{1,8})",
                                         max((line, other), key=lambda l: l["bbox"][0])["text"], re.I)
                        for other in info["lines"]):
                    lines.append(line)
                    continue
                numbered_margin_row = region in ("top", "bottom") and any(
                    candidate is not line and abs(candidate["bbox"][1] - y0) < max(2, body_size * .3)
                    and re.fullmatch(r"[\s–—\-]*(?:\d{1,4}|[ivxlcdm]{1,8})[\s–—\-]*", candidate["text"], re.I)
                    and candidate["size"] < body_size * .98 for candidate in info["lines"])
                # Deeper running headings need additional visual evidence. Do
                # not remove repeated ordinary prose simply near the page top.
                header_style = near_edge or region in ("left", "right") or line["size"] < body_size * .98 or line["text"].isupper()
                repeated_key = (region, _margin_key(line["text"]), _margin_position(line, info["height"]))
                production_footer = region == "bottom" and line["size"] < body_size * .8 and (
                    re.search(r"\.(?:indd|idml|qxd)\b", line["text"], re.I)
                    or re.fullmatch(r"\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\s+\d{1,2}:\d{2}(?:\s*[ap]m)?", line["text"], re.I))
                # Native margin boxes cannot safely crop a rotated rendering.
                if (settings.get("remove_headers", True) and margin_sized and not (mode == "auto" and unresolved_rotation)
                        and (page_number or numbered_margin_row or running_title or production_footer
                             or (header_style and repeated_key in repeated))):
                    removed = True
                    continue
                lines.append(line)
            if removed:
                warn("headers_removed", "Repeated running headers, footers, or marginal page numbers were removed. Turn off cleanup if these contain content you want to keep.", page_no, "info")
            recognition_lines = lines
            drawings = _content_drawings(page) if not original else []
            branding = title_page_mark(page, lines, drawings, body_size,
                                       recognized=info["ocr"], page_image=info["page_image"], layered=info["layered"]) if not original else None
            if branding:
                lines = [line for line in lines if line not in branding["lines"]]
            if info["masked"] or (not original and settings.get("remove_headers", True)
                                  and not lines and not info["images"] and not drawings):
                omitted.add(page_no)
                warn("blank_pages_omitted", "Blank pages and pages containing only removable running margins or print marks were omitted from the ebook. Their original source previews remain available.", page_no, "info")
                previous_page_last = None
                previous_contents = previous_index = False
                continue
            if (mode == "auto" and not original and not info["contents_heading"]
                    and quality.display_sheet(info, lines, body_size)):
                # Sparse display lettering can omit a subtitle, logo or imprint.
                # Keep the designed sheet without duplicating the OCR beneath it.
                original = info["keep_scan"] = True
                lines = []
            columns = _column_layout(lines, info["width"])
            # Try the printed gutter only on otherwise unclassified native prose.
            # Structured pages have their own geometry and independent safeguards.
            if not (columns or original or info["ocr"] or info["scan"] or info["renewed"]
                    or info["images"] or drawings or info["contents_heading"] or previous_contents
                    or in_index or branding or unresolved_rotation):
                columns = uneven_columns(lines, info["width"], body_size)
            if not (columns or original or info["ocr"] or info["page_image"] or info["contents_heading"] or in_index):
                lines = repair_opening(lines, info["width"], body_size, outline.get(page_no))
            semantic_contents = (scan_contents.get(page_no) or extract_contents(
                doc, page, lines, heading_present=info["contents_heading"], continuing=previous_contents
            )) if not original else None
            semantic_index = extract_index(
                page, _ordered_lines(lines, columns), heading_present=in_index, columns=columns,
                dehyphenate=settings.get("dehyphenate", True), compounds=settings.get("_compounds", ()),
            ) if not original and not semantic_contents else None
            table = None
            if (drawings and mode == "auto" and settings.get("include_images", True)
                    and not (original or info["ocr"] or info["ocr_failed"] or info["scan"] or info["layered"]
                             or info["images"] or branding or semantic_contents or semantic_index or in_index)):
                table = _table_blocks(page, lines, body_size, settings, assets)
                if table:
                    columns = table[1]
            reasons = _complex_reasons(page, lines, columns, info["ocr"] or info["layered"], [branding["rect"]] if branding else None) if not (original or table) else []
            section_blocks = None
            if not (original or table or info["ocr"] or info["scan"] or info["renewed"] or info["layered"]
                    or info["ocr_failed"] or semantic_contents or previous_contents or semantic_index or in_index
                    or branding or unresolved_rotation or any(r != "interleaved columns" for r in reasons)):
                sections = three_columns(lines, info["width"], body_size)
                if sections is None:
                    sections = divided_sections(lines, info["width"], body_size)
                if sections is None:
                    sections = framed_columns(lines, info["width"], body_size)
                # Only an independently verified pair can explain a printed
                # rule. Keep the no-drawings guard on all other layouts.
                check_rule = sections is None and bool(drawings) and not page.rotation
                if check_rule:
                    sections = ruled_columns(lines, info["width"], body_size, drawings)
                if sections is not None:
                    # A page-wide gutter can hide a third article or ignore
                    # changing margins on opposite sides of a divider.
                    if not info["images"] and (not drawings or check_rule):
                        section_blocks = _section_blocks(page, lines, sections, body_size, settings)
                    if section_blocks:
                        columns = sections[0][1]
                    reasons = [] if section_blocks else ["interleaved columns"]
            if (semantic_contents and semantic_contents.get("decorative_rules")
                    and "vector artwork or a ruled table" in reasons):
                reasons.remove("vector artwork or a ruled table")
            photos = info["photos"] if mode != "facsimile" and not removed else []
            if photos and "rotated or vertical text" in reasons:
                reasons.remove("rotated or vertical text")
            if unresolved_rotation and "rotated or vertical text" not in reasons:
                # Half-turns still look horizontal. Sorting by the original y
                # coordinates would silently reverse the paragraphs.
                reasons.append("unresolved page rotation")
            scan_artwork = bool(mode != "facsimile" and (info["ocr"] or info["page_image"]) and recognition_lines and _scan_has_artwork(page, recognition_lines))
            if scan_artwork:
                reasons.append("scan artwork outside recognized text")
            embedded_artwork = any(
                fitz.Rect(item["bbox"]).width >= 6 and fitz.Rect(item["bbox"]).height >= 6
                and not ((info["ocr"] or info["page_image"]) and not scan_artwork
                         and _area(fitz.Rect(item["bbox"])) > _area(page.rect) * .5)
                for item in info["images"])
            semantic_unsafe = (info["ocr_failed"] or (info["scan"] and not info["ocr"])
                               or embedded_artwork or any(reason != "fragmented layout" for reason in reasons))
            if semantic_unsafe and (semantic_contents or semantic_index):
                semantic_contents = {"fallback": "Contents share a page with artwork or uncertain reading order. The original layout is retained in automatic mode."} if semantic_contents else None
                semantic_index = None
                if embedded_artwork:
                    reasons.append("illustration alongside structured text")
            previous_contents = bool(semantic_contents and semantic_contents.get("blocks"))
            previous_index = bool(semantic_index)
            if semantic_contents and semantic_contents.get("fallback"):
                reasons.append("contents requiring layout preservation")
                warn("contents_review", semantic_contents["fallback"], page_no)
            if "verse or centered stanza layout" in reasons:
                warn("verse_review", "Centered or labelled verse was detected. Automatic mode preserves its page layout; explicit reflow may join lines and lose stanza breaks.", page_no)
            if mode != "facsimile" and not (semantic_contents and semantic_contents.get("blocks")) and visible_link(page):
                warn("links_review", "Check the printed links on these pages. Their text is retained, but the PDF link destinations may be missing.", page_no)
            if mode != "facsimile" and any(unicodedata.bidirectional(c) in ("R", "AL") for line in lines for c in line["text"]):
                warn("rtl_review", "Compare right-to-left text with the PDF. Check word order, punctuation, numbers, dots and diacritics. Automatic mode keeps uncertain layouts as page images.", page_no)
            has_columns = bool(columns or section_blocks)
            if has_columns and not semantic_index and not (semantic_contents and semantic_contents.get("blocks")):
                warn("columns", "Multiple text columns were detected. Review their reading order against the original page.", page_no)
            empty = not any(l["text"].strip() for l in lines)
            preserve = original or info["ocr_failed"] or (info["scan"] and not info["ocr"]) or empty or (mode == "auto" and bool(reasons))
            notes = []
            note_top = None
            if semantic_contents and semantic_contents.get("blocks"):
                page_blocks = semantic_contents["blocks"]
                warn("contents_reconstructed", "Printed contents entries were made selectable. PDF links and confirmed headings point to included pages. Printed labels stay as in the source edition.", page_no, "info")
            elif semantic_index:
                page_blocks = semantic_index
                warn("index_reconstructed", "Index entries and subentries retain their source order and indentation. Printed page references remain references to the source edition.", page_no, "info")
            elif table:
                page_blocks = table[0]
                total_images += 1
                warn("table_preserved", "The table stays as an image. Its caption and surrounding paragraphs can resize.", page_no, "info")
            elif section_blocks and not preserve:
                page_blocks = section_blocks
            elif preserve:
                src = f"page-{page_no}.jpg"
                content_clip = None
                if removed and mode != "facsimile" and not info["page_image"] and lines:
                    # Preserve the body layout without baking cleaned production
                    # slugs and overlapping running footers back into the ebook.
                    body_rects = [fitz.Rect(line["bbox"]) for line in lines]
                    body_rects += [fitz.Rect(drawing["rect"]) for drawing in _content_drawings(page)]
                    body_rects += [fitz.Rect(image["bbox"]) for image in info["images"]]
                    bounds = fitz.Rect(body_rects[0])
                    for rect in body_rects[1:]:
                        bounds |= rect
                    content_clip = (bounds + (-8, -8, 8, 8)) & page.rect
                    warn("preserved_margins_cropped", "Preserved layout pages were cropped to their content after running-margin cleanup. Full original pages remain in the source preview.", page_no, "info")
                _render(page, assets / src, 1800, content_clip)
                page_blocks = [_image_block(src, page_no, f"Original PDF page {page_no}")]
                preserved_pages += 1
                total_images += 1
                if info["illustrated"]:
                    warn("illustrated_pages", "Full-page artwork stays together so panels and lettering keep their positions. Zoom to read small print.", page_no, "info")
                elif info["keep_scan"]:
                    warn("scan_layout", "These scans contain artwork, display type or uncertain text. Their original layout is preserved as an image.", page_no, "info")
                elif mode != "facsimile":
                    detail = ", ".join(reasons) or ("unreadable or image-only content" if empty or info["scan"] else "uncertain text recognition")
                    warn("preserved_pages", "Some pages are preserved as images to protect their content and layout. They do not have resizable or selectable text. Inspect the source preview to decide whether to try reflow.", page_no)
                    warn(f"layout_{page_no}", f"Page {page_no} preserved: {detail}.", page_no, "info")
            elif photos and not reasons:
                page_blocks = _photo_blocks(photos, page, page_no, assets, settings)
                total_images += sum(block["type"] == "image" for block in page_blocks)
                if settings.get("include_images", True):
                    warn("illustration_captions", "Photos are paired with their printed captions. Sideways plates were turned upright.", page_no, "info")
                else:
                    warn("images_excluded", "Embedded images were excluded by your conversion setting.", page_no, "info")
            else:
                if info["renewed"] and not columns:
                    ordered_lines = scan_text.prose_rows(lines, body_size)
                else:
                    candidate = _ordered_lines(lines, columns)
                    ordered_lines = quality.order(lines, candidate)
                    if ordered_lines is not candidate:
                        warn("order_recovered", "A layout rule missed or repeated a line. Iqra restored the full set of printed lines.", page_no, "info")
                if info["renewed"] and scan_text.suspicious_prose(ordered_lines):
                    warn("scan_text_review", "A few recognized words still contain unusual letters or symbols. Compare them with the PDF.", page_no)
                if info["renewed"] and not columns:
                    ordered_lines, notes = scan_text.split_star_note(ordered_lines, info["height"])
                prose_size = body_size
                if not columns and not notes:
                    ordered_lines, notes = split_notes(ordered_lines, body_size, info["height"],
                                                       drawings=drawings, width=info["width"])
                    if drawings and not (notes or reasons or branding or in_index or info["contents_heading"]
                                         or page.rotation or info["images"] or info["ocr"] or info["scan"]
                                         or info["ocr_failed"] or info["renewed"] or info["layered"]):
                        ordered_lines, notes, prose_size = recover_note_band(
                            ordered_lines, body_size, info["height"], drawings=drawings, width=info["width"])
                if notes:
                    note_top = notes[0][1][0]["bbox"][1]
                    if current and current.get("_endnotes") and page_no not in outline and notes[0][0].isdigit():
                        previous_note = current["_endnotes"][-1]
                        continued = note_continuation(page, ordered_lines, notes, previous_note)
                        if continued:
                            previous_note["runs"] = _continued_runs(previous_note["runs"], _group_runs(continued, settings),
                                                                    settings, previous_note)
                            previous_note["_soft"] = continued[-1].get("_soft", False)
                            previous_note["source_end_page"] = page_no
                            previous_note["text"] = _text(previous_note["runs"])
                            ordered_lines = ordered_lines[:-len(continued)]
                            note_top = continued[0]["bbox"][1]
                    warn("notes_linked", "Matched references to their footnotes. Select a reference to read its note at the end of the chapter.", page_no, "info")
                elif not branding and any(l["size"] < body_size * .78 and l["bbox"][1] > info["height"] * .65
                                         and not l.get("_list_heading") and (not info["renewed"] or len(l["text"]) >= 12) for l in lines):
                    warn("footnotes", "Small text near the page bottom may be footnotes. Its text is retained, but note links must be checked manually.", page_no)
                simple = _paragraphs(ordered_lines, page_no, prose_size, settings, columns, info["images"])
                page_blocks = refine_structured_blocks(simple, ordered_lines, info["width"], prose_size, settings, columns)
                if not (columns or notes or info["ocr"] or info["page_image"]):
                    page_blocks = repair_references(page_blocks, ordered_lines, body_size, settings)
                page_blocks, fallback = quality.check_prose(ordered_lines, simple, page_blocks)
                if fallback == "simple":
                    warn("text_recovered", "Simpler paragraph formatting kept text that would otherwise be lost or duplicated.", page_no, "info")
                elif fallback:
                    # Keep every accepted row with its inline formatting, even if
                    # both paragraph strategies failed to account for its text.
                    page_blocks = [{"type": "paragraph", "source_page": page_no, "text": line["text"],
                                    "runs": line["runs"], "_top": line["bbox"][1], "_bottom": line["bbox"][3],
                                    "_structured": True} for line in ordered_lines]
                    warn("text_review", "The paragraph breaks are uncertain. All recognized lines were kept separately.", page_no)
                if reasons:
                    warn("complex_reflow", "Reflow was explicitly requested for complex pages. Verse line breaks, equations, diagrams, tables, or reading order may change; use automatic or preserve-layout mode if needed.", page_no)
                # Scan backgrounds are not useful illustrations after full-page OCR.
                if settings.get("include_images", True) and not info["ocr"]:
                    for image_index, image_info in enumerate(info["images"]):
                        rect = fitz.Rect(image_info["bbox"]) & page.rect
                        if rect.is_empty or rect.width < 6 or rect.height < 6:
                            continue
                        if info["page_image"] and _area(rect) > _area(page.rect) * .5 and lines:
                            warn("scan_background_removed", "Full-page raster backgrounds behind an existing text layer were omitted to avoid duplicating every page. Compare the source preview for any unrecognized illustrations; preserve-layout mode retains them.", page_no, "info")
                            continue
                        src = f"image-{page_no}-{image_index + 1}.jpg"
                        scale = min(3.0, 1600 / max(rect.width, rect.height, 1))
                        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, colorspace=fitz.csRGB, alpha=False)
                        pix.save(str(assets / src), jpg_quality=90)
                        image_block = _image_block(src, page_no, f"Illustration from source page {page_no}", rect.y0)
                        image_block["_left"] = rect.x0
                        if page_layout.chapter_mark(rect, info, page_blocks, outline.get(page_no)):
                            image_block["image_role"] = "chapter-mark"
                            image_block["alt"] = outline[page_no]
                        if columns:
                            middle, _ = columns
                            insert_at = next((i for i, b in enumerate(page_blocks) if
                                             (b.get("_left", 0) >= middle) == (rect.x0 >= middle) and b.get("_top", 0) > rect.y0), len(page_blocks))
                        else:
                            insert_at = next((i for i, b in enumerate(page_blocks) if b.get("_top", 0) > rect.y0), len(page_blocks))
                        page_blocks.insert(insert_at, image_block)
                        total_images += 1
                elif info["images"] and not info["ocr"]:
                    warn("images_excluded", "Embedded images were excluded by your conversion setting.", page_no)
                if info["ocr"] and info["images"]:
                    warn("scan_illustrations", "OCR pages use recognized text. Illustrations embedded in the scanned page are not separated automatically; use preserve-layout mode to retain every visual detail.", page_no)
                if branding:
                    rect = branding["rect"]
                    if settings.get("include_images", True):
                        src = f"publisher-mark-{page_no}.png"
                        scale = min(5.0, 1200 / max(rect.width, rect.height, 1))
                        page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, colorspace=fitz.csRGB, alpha=False).save(str(assets / src))
                        mark = _image_block(src, page_no, "Publisher logo: " + branding["text"], rect.y0)
                        mark["image_role"] = "publisher-mark"
                        total_images += 1
                        warn("publisher_mark_preserved", "A title-page publisher mark was retained as original artwork instead of being treated as a text heading.", page_no, "info")
                    else:
                        mark = {"id": "", "type": "paragraph", "text": branding["text"], "source_page": page_no,
                                "_top": rect.y0, "_bottom": rect.y1}
                        warn("images_excluded", "Embedded images were excluded by your conversion setting.", page_no)
                    insert_at = next((i for i, block in enumerate(page_blocks) if block.get("_top", 0) > rect.y0), len(page_blocks))
                    page_blocks.insert(insert_at, mark)
            if info.get("scan_heading") and not preserve:
                page_blocks = restore_scan_heading(page_blocks, info)
            new_title = outline.get(page_no)
            if current is None or new_title:
                current = {"id": f"chapter-{len(chapters) + 1}", "title": new_title or result_metadata["title"], "source_page": page_no, "blocks": []}
                chapters.append(current)
                previous_page_last = None
            if not page_blocks:
                # A merge across this gap would make the missing sheet look
                # covered by a paragraph's source span.
                previous_page_last = None
                continue
            # OCR measures the ink box, so chapter headings in the same face
            # can be classified at different levels depending on their marks.
            # Trust an exact match with the top-level outline at this page.
            opening = page_blocks[0]
            if (new_title and opening["type"] == "heading"
                    and opening["text"].casefold() == new_title.casefold()):
                opening["level"] = 1
            endnotes = _chapter_notes(notes, page_blocks, page_no, settings)
            # Join only unmistakable prose continuation across a page boundary.
            first = page_blocks[0]
            chronology_wrap = (previous_page_last and previous_page_last.get("_chronology_row")
                               and abs(first.get("_left", 0) - previous_page_last.get("_continuation_left", -100)) < 2)
            list_wrap = (previous_page_last and previous_page_last["type"] == "list-item"
                         and first["type"] == "paragraph" and first["text"][:1].islower()
                         and abs(first.get("_left", 0) - previous_page_last.get("_left", -100)) < body_size * .25)
            if (previous_page_last and not new_title and first["type"] == "paragraph"
                and (previous_page_last["type"] == "paragraph" or list_wrap)
                and not first.get("_structured") and (not previous_page_last.get("_structured") or chronology_wrap)):
                prev_text = previous_page_last["text"]
                matching_body = [line for line in lines if abs(line["size"] - first.get("_size", body_size)) < 1]
                body_left = min((line["bbox"][0] for line in matching_body), default=0)
                # A proper noun can begin a continued sentence. Require a long
                # preceding paragraph plus an established, unindented body edge.
                capital_continuation = (first["text"][:1].isupper() and len(prev_text.split()) >= 10 and not has_columns
                    and len(matching_body) >= 3 and abs(first.get("_left", 0) - body_left) < max(2, body_size * .2))
                # Arabic and Jawi do not have a lowercase signal. Require a
                # full final line followed by an established right margin.
                rtl_continuation = (previous_page_last.get("_rtl_full") and "_right" in first and not has_columns
                    and len(prev_text.split()) >= 10 and ARABIC.match(first["text"])
                    and sum(abs(line["bbox"][2] - first["_right"]) < body_size * .2 for line in matching_body) >= 3)
                if ((first["text"][:1].islower() or capital_continuation or rtl_continuation or chronology_wrap
                     or (not has_columns and year_continuation(prev_text, first["text"])))
                    and not re.search(r"[.!?:;؟؛۔][\"'”’»)]?\d{0,3}$", prev_text)
                    and first.get("_top", 9999) < info["height"] * .28 and previous_page_last.get("_near_bottom")
                    and abs(first.get("_size", body_size) - previous_page_last.get("_size", body_size))
                    < (max(1, body_size * .1) if first["text"][:1].islower() else 1)):
                    previous_page_last["runs"] = _continued_runs(
                        previous_page_last.get("runs", [{"text": prev_text}]), first.get("runs", []),
                        settings, previous_page_last)
                    previous_page_last["_soft"] = first.get("_soft", False)
                    previous_page_last["text"] = _text(previous_page_last["runs"])
                    previous_page_last["source_end_page"] = page_no
                    previous_page_last["_bottom"] = first.get("_bottom", 0)
                    previous_page_last["_size"] = first.get("_size", body_size)
                    previous_page_last["_rtl_full"] = first.get("_rtl_full", False)
                    page_blocks.pop(0)
            for block in page_blocks:
                if (not outline and settings.get("detect_chapters", True) and block["type"] == "heading" and block.get("level") == 1 and block.get("_top", 0) < info["height"] * .5):
                    has_prose = any(b["type"] in ("paragraph", "list-item") for b in current["blocks"])
                    if has_prose or (current["blocks"] and current["source_page"] != page_no):
                        current = {"id": f"chapter-{len(chapters) + 1}", "title": block["text"], "source_page": page_no, "blocks": []}
                        chapters.append(current)
                    elif not current["blocks"]:
                        current["title"] = block["text"]
                block_number += 1
                block["id"] = f"block-{block_number}"
                current["blocks"].append(block)
            if endnotes:
                current.setdefault("_endnotes", []).extend(endnotes)
            previous_page_last = current["blocks"][-1] if current["blocks"] else None
            if previous_page_last:
                bottom = previous_page_last.get("_bottom", 0)
                previous_page_last["_near_bottom"] = (bottom > info["height"] * .72 or
                    bool(note_top is not None and 0 <= note_top - bottom < body_size * 5))
        _progress(progress_path, 94, "Checking for missing pages and text")
        blank_pages = len(omitted)
        for page_no in quality.lost_pages(pages, chapters, omitted):
            # Last resort for an empty layout candidate. Insert the sheet at
            # its physical position, before later chapters or endnotes.
            src = f"page-{page_no}.jpg"
            _render(doc[page_no - 1], assets / src, 1800)
            sheet = _image_block(src, page_no, f"Original PDF page {page_no}")
            block_number += 1
            sheet["id"] = f"block-{block_number}"
            target = next(c for c in reversed(chapters) if c["source_page"] <= page_no)
            at = next((i for i, block in enumerate(target["blocks"]) if block["source_page"] > page_no),
                      len(target["blocks"]))
            target["blocks"].insert(at, sheet)
            preserved_pages += 1
            total_images += 1
            warn("page_recovered", "The text layout missed this sheet. Iqra restored the original page image.", page_no)
        if not chapters or not any(c["blocks"] for c in chapters):
            raise ValueError("No readable pages were found in the selected page range.")
        join_split_subheads(chapters, pages, body_size)
        for page_no in match_printed_contents(chapters, pages, body_size, doc):
            warn("contents_unlinked", "Some contents entries have no confirmed destination in this edition. Their titles and printed page labels remain readable.", page_no)
        contents_targets = {block["target_page"]: block["text"] for chapter in chapters for block in chapter["blocks"] if block["type"] == "toc-entry" and block.get("target_page")}
        for chapter in chapters:
            chapter["blocks"].extend(chapter.pop("_endnotes", []))
            printed_title = contents_targets.get(chapter["source_page"])
            if printed_title and printed_title.casefold() == chapter["title"].casefold():
                chapter["title"] = printed_title
                for block in chapter["blocks"][:3]:
                    if block["type"] == "heading" and block["text"].casefold() == printed_title.casefold():
                        block["text"] = printed_title
                        if block.get("runs"):
                            offset = 0
                            for run in block["runs"]:
                                size = len(run["text"])
                                run["text"] = printed_title[offset:offset + size]
                                offset += size
        if mode == "facsimile":
            warn("facsimile", "Every page is an image preserving the PDF appearance. Text will not resize, search, or support dictionary lookup. Small print may require zooming on an e-reader.", severity="info")
        if len(chapters) == 1 and len(selected) > 10 and preserved_pages != len(selected):
            warn("chapters_review", "No reliable chapter boundaries were found. Review the contents before export; the book currently has one section.")
        words = 0
        for chapter in chapters:
            for block in chapter["blocks"]:
                words += len(block.get("text", "").split())
                for key in list(block):
                    if key.startswith("_"):
                        del block[key]
                if block.get("runs") and not any(run.get("bold") or run.get("italic") or run.get("superscript") for run in block["runs"]):
                    block.pop("runs")
        if mode == "auto" and warnings:
            warn("quality_checked", "Iqra checked source page coverage and compared reflowed paragraphs with the extracted lines. OCR can still misread individual words.", severity="info")
        _progress(progress_path, 98, "Preparing your reading preview")
        # Page progression in an illustrated PDF can differ from the language
        # of its speech bubbles. Never reverse the document's physical order.
        page_direction = None
        if preserved_pages and preserved_pages + blank_pages == len(selected):
            _, viewer_direction = doc.xref_get_key(doc.pdf_catalog(), "ViewerPreferences/Direction")
            page_direction = {"/R2L": "rtl", "/L2R": "ltr"}.get(viewer_direction)
        return {"source_spans": True, "metadata": result_metadata, "metadata_detection": metadata_detection, "page_progression": page_direction,
                "stats": {"pages": len(selected), "total_pages": len(doc), "words": words, "chapters": len(chapters),
                 "images": total_images, "ocr_pages": ocr_pages, "preserved_pages": preserved_pages, "blank_pages": blank_pages},
                "warnings": list(warnings.values()), "chapters": chapters}
    finally:
        doc.close()
