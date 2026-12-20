"""Progressive, offline bibliographic detection across successive PDF pages.

PDF metadata is preferred when usable. Printed-page guesses retain their source
and confidence so a reader can correct them rather than treating inference as fact.
"""
from __future__ import annotations

import collections
import json
import time
import re
import unicodedata
from pathlib import Path
from typing import Optional

import pymupdf as fitz

from .storage import ocr_directory, resolve_ocr_language
from .native_rtl import native_text_dict

DEFAULT_SEARCH_SECONDS = 180
GENERIC = re.compile(r"^(?:(?:untitled|unknown(?: author)?|anonymous(?: author)?|no author|not specified|unspecified|none|null|n/a|source|document|scan(?:ned)?|book|pdf|default|admin(?:istrator)?|user|owner|author|title|test|untitled document)(?:[ _-]*\d+)?)$", re.I)
TOOLS = re.compile(r"(?:microsoft\s+(?:word|office|print)|acrobat|adobe|libreoffice|openoffice|pdfcreator|pdf24|scanner|camscanner|scanner\s+user|windows\s+user)", re.I)
DETAILS = re.compile(r"\b(?:copyright|isbn|issn|published|publisher|publishing|press|printing|printed|edition|editions|revised|reprint|illustrated|illustrations|translated|translator|translation|foreword|preface|introduction|contents|acknowledg(?:e)?ments|all rights|reserved|library|project gutenberg|www\.|https?://)\b", re.I)
CHAPTER = re.compile(r"^(?:chapter|part|section|volume|book)\s+(?:[ivxlcdm]+|\d+)\b", re.I)
_BYLINE_MARKS = r"[\u0640\u064b-\u065f\u0670\u06d6-\u06ed]*"
_RTL_AUTHOR_LABEL = "(?:" + "|".join(
    "".join(re.escape(char) + _BYLINE_MARKS for char in label)
    for label in ("تأليف", "تاليف", "بقلم", "المؤلف", "المؤلفة",
                  "من تأليف", "من تاليف", "للمؤلف", "للمؤلفة",
                  "اوليه", "دتوليس اوليه", "ديتوليس اوليه", "ڤنوليس", "ڤڠارڠ")
) + ")"
_RTL_BYLINE = re.compile(r"^" + _RTL_AUTHOR_LABEL + r"(?:\s|:|$)")
_RTL_OTHER = {"ترجمة", "الترجمة", "تحقيق", "تقديم", "إعداد", "اعداد", "رسوم", "مراجعة",
              "الناشر", "النشر", "ترجمهن", "ڤنربيت", "ڤڽونتيڠ"}
BYLINE = re.compile(r"^(?:by\s+|written\s+by\s+|author\s*:\s*|"
                    + _RTL_AUTHOR_LABEL + r"(?:\s*:\s*|\s+))(.+)$", re.I)
BYLINE_LABEL = re.compile(r"^(?:by|written by|author\s*:?|"
                          + _RTL_AUTHOR_LABEL + r"\s*:?)$", re.I)
# These labels occur in both Malay and Indonesian. PDFs often omit /Lang.
# Keep the remainder separate so a label on its own can use a nearby row.
_MS_ID_BYLINE = re.compile(r"^(?:ditulis oleh|oleh|pengarang|penulis)(?:\s*:\s*|\s+|$)(.*)$", re.I)
_MS_ID_OTHER = re.compile(
    r"^(?:penerbit|diterbitkan|hak cipta|terjemahan|diterjemahkan|penerjemah|penterjemah|"
    r"ilustrasi|ilustrator|penyunting|disunting|penyusun|disusun)(?: oleh)?(?:\s*:\s*|\s+|$)(.*)$", re.I)
AUTHOR_LOCATIONS = {"london", "new york", "boston", "toronto", "chicago", "paris", "new delhi", "singapore", "malaysia", "united states", "great britain"}


def _clean(value) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = re.sub(r"\s+", " ", text)
    text = "".join(c for c in text if unicodedata.category(c) not in {"Cc", "Cs"})
    return re.sub(r"\s+", " ", text).strip()


def _record(value="", source="none", confidence="low", page=None, evidence=None):
    record = {"value": value, "source": source, "confidence": confidence}
    if page is not None:
        record["page"] = page
    if evidence:
        record["evidence"] = _clean(evidence)[:240]
    return record


def _metadata_value(value, field):
    value = _clean(value)
    stem = re.sub(r"\.(?:pdf|docx?|odt|rtf)$", "", value, flags=re.I)
    if not value or len(value) > 500 or GENERIC.fullmatch(stem) or TOOLS.search(value) or re.fullmatch(r"(?:some|your|my|sample|example|test|placeholder)[ _-]*(?:title|author|name)(?:[ _-]*\d+)?", stem, re.I):
        return ""
    if value.count("\ufffd") or re.fullmatch(r"[\d\W_]+", value):
        return ""
    if field == "author" and ("@" in value or "\\" in value or "/Users/" in value or re.fullmatch(r"(?:[A-Z]:)?[/\\].*", value)):
        return ""
    return value


def _page_lines(page, data):
    result = []
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            if line.get("_logical") is False:
                # Do not suggest a title or name from an ambiguous text layer.
                continue
            spans = line.get("spans", [])
            text = _clean("".join(span.get("text", "") for span in spans))
            if not text:
                continue
            weights = [(float(span.get("size", 12)), max(1, len(span.get("text", "")))) for span in spans]
            size = sum(s * n for s, n in weights) / max(1, sum(n for _, n in weights))
            bbox = tuple(line["bbox"])
            centered = abs((bbox[0] + bbox[2]) / 2 - page.rect.width / 2) < page.rect.width * .15
            result.append({"text": text, "size": size, "bbox": bbox, "centered": centered,
                           "width": page.rect.width, "height": page.rect.height, "dir": tuple(line.get("dir", (1, 0)))})
    return sorted(result, key=lambda line: (round(line["bbox"][1], 1), line["bbox"][0]))


def _looks_title(line):
    text = line["text"]
    local = _MS_ID_BYLINE.match(text)
    # A display title can itself start with "Penulis" or "Oleh".
    if local and (not local[1] or _ms_id_name(local[1]) or _oleh_name(local[1])):
        return False
    return (2 <= len(text) <= 180 and 1 <= len(text.split()) <= 18
            and not GENERIC.fullmatch(text) and not DETAILS.search(text)
            and not CHAPTER.match(text) and not BYLINE.match(text) and not BYLINE_LABEL.match(text)
            and not re.fullmatch(r"[\d\W_]+", text) and not text.endswith((".", ";", "!", "?"))
            and line["bbox"][1] < line["height"] * .72 and line["bbox"][1] > line["height"] * .04)


def _unmarked(value):
    return "".join(c for c in value if not unicodedata.category(c).startswith("M")
                   and c not in "\u0640\u061c\u200e\u200f")


def _looks_author(value, explicit=False):
    value = _clean(value)
    if not value or len(value) > 150 or GENERIC.fullmatch(value) or DETAILS.search(value) or TOOLS.search(value):
        return False
    if value.casefold() in AUTHOR_LOCATIONS or any(c in value for c in "@/:;!?0123456789"):
        return False
    if _MS_ID_BYLINE.match(value) or _MS_ID_OTHER.match(value):
        return False
    if CHAPTER.match(value) or value.endswith(","):
        return False
    words = value.split()
    if not 1 <= len(words) <= (12 if explicit else 6):
        return False
    if not any(c.isalpha() for c in value):
        return False
    if any(c.isalpha() and "ARABIC" in unicodedata.name(c, "") for c in value):
        # Arabic and Jawi have no uppercase letters. Only an explicit byline
        # supplies authorship evidence; a bare RTL sentence is never a name.
        if not explicit:
            return False
        plain = _unmarked(value)
        if any(not (c.isalpha() or c.isspace() or c in "-'’") for c in plain):
            return False
        name_words = plain.split()
        # A second role in the same row can introduce another person's name.
        # Arabic can join the conjunction waw directly to the role.
        if any(word in _RTL_OTHER or word.removeprefix("و") in _RTL_OTHER for word in name_words):
            return False
        # A label can occur at the start of prose ("the author explains ...",
        # or Jawi "oleh sebab ..."). These are not contributor credits.
        if not name_words or _RTL_BYLINE.match(plain) or name_words[0] in {
            "هذا", "هذه", "ذلك", "تلك", "هو", "هي", "هم", "نحن", "الذي", "التي",
            "يشرح", "يتحدث", "يقول", "يكتب", "قال", "في", "من", "عن", "على", "مع", "ثم",
            "كتب", "كتاب", "الكتاب", "مؤلفات", "أيضا", "ايضا", "الحق", "حقوق", "دار", "قسم",
            "أعمال", "اعمال", "عدة", "إصدارات", "اصدارات",
            "سبب", "سباب", "کران", "كران", "ايت", "بوکو", "يڠ", "اداله", "اين", "ايني", "دان",
        }:
            return False
        return True
    if explicit:
        # "By the time we reached ..." is prose, even at the start of a line.
        # Names can contain lowercase particles or deliberate lowercase initials
        # (e. e. cummings), but sentence structure is not authorship evidence.
        if value.endswith(".") and not re.search(r"\b(?:Jr|Sr)\.$", value, re.I):
            return False
        if words[0].casefold() in {"the", "a", "an", "then", "now", "this", "that", "any", "some", "many", "most", "chance", "contrast", "comparison", "morning", "night", "noon", "midnight", "doing", "using", "following", "making", "reading"}:
            return False
        particles = {"de", "del", "da", "di", "van", "von", "bin", "binti", "al", "el", "le", "du", "la", "and", "&", "of"}
        if len(words) == 1:
            return any(c.isupper() for c in value)
        capitalized = all(word.casefold() in particles or next((c for c in word if c.isalpha()), "").isupper()
                          or bool(re.fullmatch(r"(?:[^\W\d_]\.)+", word)) for word in words)
        lowercase_name = (len(words) <= 4 and all(word.strip(".'’-\u2019").isalpha() or re.fullmatch(r"(?:[^\W\d_]\.)+", word) for word in words)
                          and not any(word.casefold() in {"we", "you", "he", "she", "it", "they", "time", "means", "end", "way", "all", "our", "their", "with", "were", "was", "is", "are"} for word in words))
        return bool(capitalized or lowercase_name)
    # A bare name needs person-like casing. This deliberately misses uncertain
    # lowercase names and institutional credits instead of inventing an author.
    particles = {"de", "del", "da", "di", "van", "von", "bin", "binti", "al", "el", "le", "du", "la", "and", "&"}
    if len(words) < 2:
        return False
    if any(word.casefold() in {"a", "an", "the", "for", "with", "in", "on", "at", "to", "of", "from", "is", "was", "are", "novel", "story", "stories", "books", "company", "limited", "inc", "ltd", "university", "institute", "foundation"} for word in words):
        return False
    return all(word.casefold() in particles or next((c for c in word if c.isalpha()), "").isupper() for word in words)


def _ms_id_name(value):
    """'Oleh' also introduces prose. Require name-like casing even after a label."""
    if not value or len(value) > 150 or BYLINE.match(value) or BYLINE_LABEL.match(value):
        return False
    for person in re.split(r"\s+dan\s+", value, flags=re.I):
        if not _looks_author(person, explicit=True):
            return False
        words = person.split()
        if words[0].casefold() in {"sebab", "kerana", "karena", "yang", "itu", "ini", "buku", "dan", "adalah", "pihak"}:
            return False
        if any(not word[0].isupper() and word.casefold() not in {"bin", "binti", "al", "de", "van", "von"}
               for word in words):
            return False
    return True


def _adjacent_credit(previous, line, *, rtl=False):
    gap = line["bbox"][1] - previous["bbox"][3]
    edge = 2 if rtl else 0
    aligned = ((previous["centered"] and line["centered"])
               or abs(line["bbox"][edge] - previous["bbox"][edge]) < 20)
    return aligned and -previous["size"] * .35 <= gap < max(35, previous["size"] * 2)


def _ms_id_label_above(lines, index, *, nearby=True):
    if index == 0:
        return None
    previous = lines[index - 1]
    label = _MS_ID_BYLINE.match(previous["text"]) or _MS_ID_OTHER.match(previous["text"])
    if label and not label[1] and (not nearby or _adjacent_credit(previous, lines[index])):
        return label
    return None


def _ms_id_credit(lines, index, *, name_context=False):
    """Return a printed Malay or Indonesian credit and its original evidence."""
    text = lines[index]["text"]
    inline = _MS_ID_BYLINE.match(text)
    above = _ms_id_label_above(lines, index)
    if above and above.re is _MS_ID_BYLINE and _oleh_name(text):
        # A preceding author label already establishes the role.
        start, value = index - 1, text
    elif inline:
        if name_context and len(text.split()) == 2 and _oleh_name(text):
            # Apply the bare-name layout checks in _credit instead.
            return None
        start, value = index, inline[1]
    else:
        if not above or above.re is not _MS_ID_BYLINE:
            return None
        start, value = index - 1, text
    if not (_ms_id_name(value) or _oleh_name(value)):
        return None
    # "Terjemahan / Oleh / Mira" credits a translator, even across rows.
    prefix = _ms_id_label_above(lines, start)
    if prefix and prefix.re is _MS_ID_OTHER and lines[start]["text"].casefold().startswith("oleh"):
        return None
    if index + 1 < len(lines):
        following = lines[index + 1]
        if (re.match(r"^dan\s+", following["text"], re.I) and _adjacent_credit(lines[index], following)
                and _ms_id_name(value + " " + following["text"])):
            value += " " + following["text"]
            index += 1
    evidence = " ".join(line["text"] for line in lines[start:index + 1])
    return "author", value, evidence, "high"


def _flush_right(main, line):
    return (not main["centered"] and main["bbox"][2] > main["width"] * .7
            and abs(line["bbox"][2] - main["bbox"][2]) <= min(12, main["size"] * .4))


def _right_stack(group):
    return len(group["lines"]) >= 2 and all(_flush_right(group["main_line"], item) for item in group["lines"])


def _title_groups(lines, body_size):
    candidates = []
    for index, line in enumerate(lines):
        if not _looks_title(line) or _ms_id_label_above(lines, index):
            continue
        if (index and _RTL_BYLINE.match(lines[index - 1]["text"])
                and BYLINE_LABEL.fullmatch(lines[index - 1]["text"])
                and _adjacent_credit(lines[index - 1], line, rtl=True)):
            continue
        # At least a clear display-sized heading or a size contrast with body
        # text is needed. Plain prose on the first page is not a book title.
        if line["size"] < 17 and line["size"] < body_size * 1.35:
            continue
        group = [line]
        if index:
            before = lines[index - 1]
            gap = line["bbox"][1] - before["bbox"][3]
            # Covers often set a connecting phrase ("THE ART OF") in smaller
            # type above the main title. Only join clear connecting phrases,
            # not accolades, series marketing, or unrelated cover labels.
            if (before["centered"] and line["centered"] and _looks_title(before)
                and .25 <= before["size"] / line["size"] < .84 and 0 <= gap <= line["size"] * 1.4
                and len(before["text"].split()) <= 8
                and re.search(r"\b(?:of|the|and|a|an|to|in|for|with|on|at|beyond|through)$", before["text"], re.I)
                and not re.search(r"\b(?:bestsell\w*|award\w*|winner|series|author|acclaimed)\b", before["text"], re.I)):
                group.insert(0, before)
        previous = line
        for following in lines[index + 1:index + 4]:
            gap = following["bbox"][1] - previous["bbox"][3]
            aligned = ((line["centered"] and following["centered"])
                       or abs(line["bbox"][0] - following["bbox"][0]) < 20
                       or (_flush_right(line, following) and line["text"].isupper() == following["text"].isupper()))
            if (not _looks_title(following) or not .84 <= following["size"] / line["size"] <= 1.18
                or gap < -line["size"] * .35 or gap > line["size"] * .8 or not aligned):
                break
            group.append(following)
            previous = following
        text = " ".join(item["text"] for item in group)
        if len(text) > 220 or len(text.split()) > 24:
            continue
        score = min(line["size"] / max(body_size, 1), 4) * 20 + line["size"] + (12 if line["centered"] else 0)
        # Prefer an entire multi-line heading over its second/third line.
        score += (len(group) - 1) * 10
        candidates.append({"text": text, "lines": group, "score": score, "index": index, "main_line": line})
    return candidates


def _progress(path, scanned, total, complete=False, reason=None, progress_range=(0, 100)):
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = f"Searching page {min(scanned + 1, total)} of {total} for the title and author"
    if complete:
        stage = "Title and contributor found" if reason == "found" else "Finished searching the PDF"
    low, high = progress_range
    percentage = high if complete else low + (high - low) * scanned / max(total, 1) * .95
    state = {"stage": stage, "progress": int(percentage),
             "pages_scanned": scanned, "total_pages": total}
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    temporary.replace(target)


def _core_lines(lines):
    return [line for line in lines if line["bbox"][1] > line["height"] * .035
            and line["bbox"][3] < line["height"] * .88
            and line["bbox"][2] > line["width"] * .08
            and line["bbox"][0] < line["width"] * .92
            and abs(line.get("dir", (1, 0))[1]) < .15]


def _merge_ocr_band(lines, mapped, bottom):
    """Prefer the intact full-page row when the title crop cuts through its ink."""
    continuing = [line for line in lines if line["bbox"][3] > bottom]
    crossing = [fitz.Rect(line["bbox"]) for line in continuing if line["bbox"][1] < bottom]
    merged = list(continuing)
    for line in mapped:
        box = fitz.Rect(line["bbox"])
        # A clipped row can differ by many letters. Require alignment with the
        # crossing row and the crop edge so nearby headings remain independent.
        if bottom - box.y1 < max(2, box.height * .25) and any(
                abs(box.y0 - other.y0) < max(3, box.height * .4)
                and abs(box & other) > .7 * abs(box) for other in crossing):
            continue
        merged.append(line)
    unique = []
    for line in sorted(merged, key=lambda row: (round(row["bbox"][1], 1), row["bbox"][0])):
        if not any(_clean(old["text"]).casefold() == _clean(line["text"]).casefold()
                   and abs(old["bbox"][1] - line["bbox"][1]) < 12 for old in unique):
            unique.append(line)
    return unique


def _ocr_lines(page, flags, language, tessdata, *, retain_arabic=False):
    from . import rtl_ocr
    codes = language.split("+")
    rtl = [code for code in codes if code in {"ara", "jawi"}]
    if rtl and len(codes) == len(rtl) and rtl_ocr.RTL_PYTHON.is_file():
        return rtl_ocr.recognize(page, rtl, tessdata, retain_arabic=retain_arabic)
    # Jawi has its own recognition model. A Tesseract probe with Arabic
    # identifies the script on multilingual scans without loading Kraken for
    # ordinary Latin pages.
    probe = [code for code in codes if code != "jawi"]
    if "jawi" in rtl and "ara" not in probe and (tessdata / "ara.traineddata").is_file():
        probe.append("ara")
    language = "+".join(probe)
    tp = page.get_textpage_ocr(flags=flags, language=language, dpi=220, full=True, tessdata=str(tessdata))
    lines = _page_lines(page, page.get_text("dict", flags=flags, textpage=tp))
    can_read_rtl = rtl and rtl_ocr.RTL_PYTHON.is_file()
    if can_read_rtl and rtl_ocr.predominantly_arabic_script(lines):
        return rtl_ocr.recognize(page, rtl, tessdata, lines, retain_arabic=retain_arabic)
    # Full-page segmentation can omit a large condensed display title. A second
    # OCR pass over the upper band gives it independent layout context. Coordinates
    # are restored to the source page; the source PDF is never changed.
    clip = fitz.Rect(page.rect.width * .05, page.rect.height * .03, page.rect.width * .95, page.rect.height * .30)
    pix = page.get_pixmap(clip=clip, dpi=180, colorspace=fitz.csRGB, alpha=False)
    with fitz.open() as temporary:
        cropped = temporary.new_page(width=clip.width, height=clip.height)
        cropped.insert_image(cropped.rect, pixmap=pix)
        tp = cropped.get_textpage_ocr(flags=flags, language=language, dpi=220, full=True, tessdata=str(tessdata))
        top_lines = _page_lines(cropped, cropped.get_text("dict", flags=flags, textpage=tp))
    if top_lines:
        mapped = []
        for line in top_lines:
            x0, y0, x1, y1 = line["bbox"]
            line["bbox"] = (x0 + clip.x0, y0 + clip.y0, x1 + clip.x0, y1 + clip.y0)
            line["width"], line["height"] = page.rect.width, page.rect.height
            line["centered"] = abs((line["bbox"][0] + line["bbox"][2]) / 2 - page.rect.width / 2) < page.rect.width * .15
            mapped.append(line)
        lines = _merge_ocr_band(lines, mapped, clip.y1)
        # A sparse title page may show its first script evidence only here.
        if can_read_rtl and rtl_ocr.predominantly_arabic_script(lines):
            return rtl_ocr.recognize(page, rtl, tessdata, lines, retain_arabic=retain_arabic)
    return lines


def _oleh_name(value):
    """A person's name can start with Oleh, even after an explicit credit."""
    first, _, rest = value.partition(" ")
    return first in {"Oleh", "OLEH"} and len(value) <= 150 and _ms_id_name(rest)


def _credit(lines, group=None, *, name_context=False):
    def bare_oleh(text):
        return name_context and len(text.split()) == 2 and _oleh_name(text)

    candidates = []
    claimed = None
    inline_editor = re.compile(r"^(?:edited by|editors?\s*:)\s*(.+)$", re.I)
    editor_label = re.compile(r"^(?:edited by|editors?\s*:?)$", re.I)
    inline_compiler = re.compile(r"^(?:compiled by|compilers?\s*:)\s*(.+)$", re.I)
    compiler_label = re.compile(r"^(?:compiled by|compilers?\s*:?)$", re.I)
    for index, line in enumerate(lines):
        text = _clean(line["text"])
        if index == claimed or line["bbox"][1] > line["height"] * .85:
            continue
        local = _ms_id_credit(lines, index, name_context=name_context)
        if local:
            candidates.append(local)
            continue
        rtl = _RTL_BYLINE.match(text)
        if (rtl and index and _unmarked(lines[index - 1]["text"]).rstrip(": ") in _RTL_OTHER
                and _adjacent_credit(lines[index - 1], line, rtl=True)):
            # A separate translation or foreword label owns the byline below.
            continue
        match = BYLINE.match(text)
        editor = inline_editor.match(text)
        compiler = inline_compiler.match(text)
        role = "compiler" if compiler or compiler_label.fullmatch(text) else "editor" if editor or editor_label.fullmatch(text) else "author"
        explicit = compiler or editor or match
        value = explicit.group(1).strip() if explicit else ""
        evidence = text
        if not value and (BYLINE_LABEL.fullmatch(text) or editor_label.fullmatch(text) or compiler_label.fullmatch(text)) and index + 1 < len(lines):
            following = lines[index + 1]
            if rtl and not _adjacent_credit(line, following, rtl=True):
                continue
            if following["bbox"][1] - line["bbox"][3] < max(35, line["size"] * 2):
                value = _clean(following["text"])
                evidence += " " + value
                # Credits often put the second contributor on a separate line.
                for next_line in lines[index + 2:index + 4]:
                    if (re.match(r"^(?:and|&)\s+", next_line["text"], re.I)
                        and next_line["bbox"][1] - following["bbox"][3] < max(30, following["size"] * 2)
                        and _looks_author(re.sub(r"^(?:and|&)\s+", "", next_line["text"], flags=re.I), explicit=True)):
                        value += " " + next_line["text"]
                        evidence += " " + next_line["text"]
                        following = next_line
                    else:
                        break
        given_name = _oleh_name(value)
        if value and (_looks_author(value, explicit=True) or given_name):
            if not explicit and given_name:
                # A stacked editor or compiler credit owns the next row.
                # Do not reinterpret its given name as a second author label.
                claimed = index + 1
            candidates.append((role, value, evidence, "high"))
    if candidates:
        candidates.sort(key=lambda candidate: candidate[0] != "author")
        return candidates[0]
    if group:
        bottom = group["lines"][-1]["bbox"][3]
        size = group["main_line"]["size"]
        right_stack = _right_stack(group)
        names = []
        for index, line in enumerate(lines):
            # A translator or a distant name after a label cannot safely
            # double as an unlabelled author.
            if (_ms_id_label_above(lines, index, nearby=False) or BYLINE.match(line["text"])
                    or inline_editor.match(line["text"]) or inline_compiler.match(line["text"])):
                continue
            gap = line["bbox"][1] - bottom
            if (5 < gap < line["height"] * .32 and .35 * size <= line["size"] <= .85 * size
                and (line["centered"] or abs(line["bbox"][0] - group["main_line"]["bbox"][0]) < 20
                     or (right_stack and _flush_right(group["main_line"], line)))
                and (_looks_author(line["text"]) or bare_oleh(line["text"]))
                and line["text"].casefold() not in group["text"].casefold()):
                names.append(line)
        if len(names) == 1:
            return "author", names[0]["text"], names[0]["text"], "low"
    return None


def _with_subtitle(group, lines):
    group = {**group, "lines": list(group["lines"])}
    previous = group["lines"][-1]
    bottom = previous["bbox"][3]
    size = group["main_line"]["size"]
    additional = []
    maximum_gap = max(24, size * (1.6 if _credit(lines) else .8))
    # A narrow display title can open into a much wider subtitle. Accept
    # extra space only if the stack, subtitle and credit share a right edge.
    main = group["main_line"]
    credit = _credit(lines, group) if _right_stack(group) else None
    credit_top = next((row["bbox"][1] for row in lines
                       if credit and row["text"] == credit[2] and _flush_right(main, row)), 0)
    for line in lines:
        if line["bbox"][1] <= previous["bbox"][1] or line in group["lines"]:
            continue
        gap = line["bbox"][1] - bottom
        # Font ascent/descent boxes can overlap even when printed lines are
        # distinct. Follow their vertical order, allowing only a small overlap;
        # skipping an overlapping first line would silently truncate a subtitle.
        minimum_gap = -min(previous["size"], line["size"]) * .35
        continuation = bool(additional and re.search(r"\b(?:of|the|and|to|in|for)$", additional[-1]["text"], re.I))
        right_subtitle = credit_top > line["bbox"][3] and _flush_right(main, line)
        if (gap < minimum_gap or gap > (size * 2 if right_subtitle else maximum_gap)
            or not .3 <= line["size"] / size < .84
            or len(line["text"].split()) < 3 or not _looks_title(line)
            or _MS_ID_BYLINE.match(line["text"]) or _MS_ID_OTHER.match(line["text"])
            or re.match(r"^(?:(?:edited|compiled) by|editors?\b|compilers?\b)", line["text"], re.I)
            or (not continuation and _looks_author(line["text"]))):
            break
        if not (right_subtitle or line["centered"] and main["centered"]):
            break
        additional.append(line)
        previous = line
        bottom = line["bbox"][3]
        if len(additional) >= 3:
            break
    if additional:
        group["text"] += ": " + " ".join(line["text"] for line in additional)
        group["lines"].extend(additional)
    return group


def _corroborate_spacing(value, native_lines):
    """Recover spacing only when independent native text has identical characters.

    A footer citation can corroborate OCR joining two names. This never substitutes
    an approximate match or invents characters that are absent from the PDF.
    """
    key = "".join(c.casefold() for c in value if c.isalnum())
    if len(key) < 12:
        return value
    for line in native_lines:
        text = line["text"]
        positions = []
        folded = []
        for index, char in enumerate(text):
            if char.isalnum():
                folded.extend(char.casefold())
                positions.extend([index] * len(char.casefold()))
        compact = "".join(folded)
        offset = compact.find(key)
        if offset >= 0:
            found = text[positions[offset]:positions[offset + len(key) - 1] + 1]
            return re.sub(r"\s*:\s*", ": ", found)
    return value


_NOISY_TYPE = re.compile(r"[A-Za-z][(|~\\?•][A-Za-z]|[?•|~\\/][^\w\s]{2,}|\ufffd")


def _noisy_title_layer(page, lines):
    """An invisible search layer can contain many characters but misread display type."""
    if not any(line["size"] >= 17 and _looks_title(line) for line in lines):
        return False
    if not any(_NOISY_TYPE.search(line["text"]) for line in lines):
        return False
    if not any(abs(fitz.Rect(img["bbox"]) & page.rect) >= .8 * abs(page.rect)
               for img in page.get_image_info()):
        return False
    traces = page.get_texttrace()
    return bool(traces) and all(span["type"] == 3 for span in traces)


def _confirms_layer(lines, recognized):
    # Keep the search layer unless a cleaner reading confirms two display
    # rows, most of the page and at least half of the credit's name tokens.
    if (any(_NOISY_TYPE.search(line["text"]) for line in recognized)
            or sum(len(line["text"]) for line in recognized) < sum(len(line["text"]) for line in lines) * .65):
        return False
    anchors = {line["text"].casefold() for line in lines if line["size"] >= 17 and _looks_title(line)}
    words = {word.casefold() for line in lines for word in line["text"].split()}
    for group in _title_groups(recognized, 14):
        if len(anchors.intersection(line["text"].casefold() for line in group["lines"])) < 2:
            continue
        credit = _credit(recognized, group)
        if credit:
            names = set(credit[1].casefold().split()) - {"and", "&"}
            if names and len(names & words) * 2 >= len(names):
                return True
    return False


def _source_tag(title, filename):
    """Remove a file service tag only when the filename repeats that exact host."""
    match = re.search(r"\s+[|–—-]\s+(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,12})/?$", title, re.I)
    if not match or not filename:
        return title
    host = match[1].lower()
    name = Path(filename).stem.lower()
    base = title[:match.start()].strip()
    if (len(base.split()) >= 2 and re.search(r"pdf|ebooks?|downloads?", host)
            and re.search(r"(?<![a-z0-9.])" + re.escape(host) + r"(?![a-z0-9.])", name)):
        return base
    return title


def detect_document_metadata(doc, settings=None, source_name=None, progress_path=None,
                             time_budget=DEFAULT_SEARCH_SECONDS, progress_range=(0, 100)):
    """Search successive pages until a credible title/contributor pair is found.

    There is no fixed opening-page cutoff. A wall-clock budget bounds unusually
    expensive scans and is reported explicitly rather than claiming a full search.
    """
    settings = settings or {}
    started = time.monotonic()
    total = len(doc)
    raw = doc.metadata or {}
    title = _source_tag(_metadata_value(raw.get("title"), "title"), source_name)
    author = _metadata_value(raw.get("author"), "author")
    result = {"title": _record(title, "pdf_metadata", "high", evidence=title) if title else _record(),
              "author": _record(author, "pdf_metadata", "high", evidence=author) if author else _record()}
    scanned = 0
    reason = "found" if title and author else "end"
    if title and author:
        result["search"] = {"pages_scanned": 0, "total_pages": total, "complete": True, "stop_reason": "found"}
        _progress(progress_path, 0, total, True, "found", progress_range)
        return result
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
    # Only an explicit language can disambiguate a bare two-word name.
    # The UI's default English setting is not evidence about the source.
    try:
        kind, tag = doc.xref_get_key(doc.pdf_catalog(), "Lang")
        source_language = tag.strip().lower().split("-")[0] if kind == "string" else ""
    except (RuntimeError, ValueError):
        source_language = ""
    name_context = source_language in {"en", "eng", "uk", "ukr"}
    language = resolve_ocr_language(settings.get("ocr_language", "auto"))
    tessdata = ocr_directory()
    fallback = None
    normalize = lambda value: re.sub(r"\W+", "", value).casefold()
    for page_index in range(total):
        if time.monotonic() - started >= max(0, float(time_budget)):
            reason = "budget"
            break
        _progress(progress_path, scanned, total, progress_range=progress_range)
        page = doc[page_index]
        native_lines = _page_lines(page, native_text_dict(page, flags))
        lines = _core_lines(native_lines)
        source = "page_text"
        body_chars = sum(len(line["text"]) for line in lines)
        # Footer/copyright text cannot establish that the main page is readable.
        # Outlined font glyphs are drawings rather than embedded images.
        if body_chars <= 500 and settings.get("ocr", "auto") != "off" and language:
            sparse = body_chars < 100
            if ((sparse and (page.get_image_info() or page.get_drawings()))
                    or (not sparse and _noisy_title_layer(page, lines))):
                try:
                    recognized = _core_lines(_ocr_lines(page, flags, language, tessdata))
                    if recognized and (sparse or _confirms_layer(lines, recognized)):
                        lines, source = recognized, "ocr"
                except Exception:
                    pass
        scanned += 1
        fonts = collections.Counter()
        for line in lines:
            fonts[round(line["size"])] += len(line["text"])
        body_size = min(14, fonts.most_common(1)[0][0]) if fonts else 12
        groups = sorted(_title_groups(lines, body_size), key=lambda item: item["score"], reverse=True)
        groups = [_with_subtitle(group, lines) for group in groups]
        if source == "ocr":
            for group in groups:
                group["text"] = _corroborate_spacing(group["text"], native_lines)
        if groups and fallback is None:
            fallback = _record(groups[0]["text"], source, "medium", scanned, groups[0]["text"])
        # A page with both a display title and a credible contributor is stronger
        # evidence than an earlier half-title, marketing page, or running header.
        for group in groups:
            if title and normalize(title) not in normalize(group["text"]) and normalize(group["text"]) not in normalize(title):
                continue
            credit = _credit(lines, group, name_context=name_context)
            if author and not title:
                result["title"] = _record(group["text"], source, "medium", scanned, group["text"])
                reason = "found"
                break
            if not credit:
                continue
            role, value, evidence, confidence = credit
            if not title:
                result["title"] = _record(group["text"], source, "medium", scanned, group["text"])
            if not author:
                result["author"] = _record(value, source, "medium" if source == "ocr" and confidence == "high" else confidence, scanned, evidence)
                if role != "author":
                    result["author"]["role"] = role
                elif (source_language in {"", "und", "mul"} and len(evidence.split()) == 2
                      and _oleh_name(evidence) and evidence.endswith(" " + value)
                      and any(line["text"] == evidence for line in lines)):
                    # A single unlabelled line can also be a full name. A
                    # stacked label and name have identical joined evidence.
                    result["author"]["ambiguous_name"] = True
            reason = "found"
            break
        if reason == "found":
            break
    if not result["title"]["value"]:
        if fallback:
            result["title"] = fallback
        else:
            filename = Path(source_name or getattr(doc, "name", "") or "Untitled book").stem
            filename = _clean(re.sub(r"[_]+", " ", filename))[:500] or "Untitled book"
            result["title"] = _record(filename, "filename", "low", evidence=source_name or filename)
    result["search"] = {"pages_scanned": scanned, "total_pages": total, "complete": reason != "budget", "stop_reason": reason}
    if reason == "budget":
        result["search"]["message"] = "The search time limit was reached before every page could be checked. Review the suggestions or try again with a clearer PDF."
    elif reason == "end" and not result["author"]["value"]:
        result["search"]["message"] = "Every page was checked, but no reliable contributor credit was found."
    _progress(progress_path, scanned, total, reason != "budget", reason, progress_range)
    return result


def detect_pdf_metadata(pdf_path: str, settings: Optional[dict] = None, source_name: Optional[str] = None,
                        progress_path: Optional[str] = None, time_budget=DEFAULT_SEARCH_SECONDS, progress_range=(0, 100)) -> dict:
    """Return title/contributor suggestions without changing a PDF or saved book."""
    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        raise ValueError("This file could not be opened as a PDF.") from exc
    try:
        if not doc.is_pdf or not 0 < len(doc) <= 1500:
            raise ValueError("Choose a PDF with between 1 and 1500 pages.")
        if doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get("encryption"):
            raise ValueError("This PDF is encrypted or password-protected. Use an unprotected copy from its authorized source.")
        return detect_document_metadata(doc, settings, source_name, progress_path, time_budget, progress_range)
    finally:
        doc.close()
