"""Recover navigation from scanned contents and display headings."""
from __future__ import annotations

from collections import Counter, defaultdict
import re
from statistics import median
import unicodedata

from .contents import CONTENTS_HEADING
from .contents_matching import _folio, _printed_folios


_PAGE_ID = re.compile(
    r"^(?P<stem>.*?)(?:^|[\s_.-])(?:page|pg|scan)[\s_.-]*\d+(?:[_ -]\d*[lr])?(?:\.(?:jpg|tiff?|png|pdf))?$",
    re.I,
)
_NARROW_MARKS = {"]", "|", "!"}


def filter_page_bookmarks(toc, page_count):
    """Ignore dense series of scanner IDs, keeping any real outline entries."""
    groups = defaultdict(list)
    for i, (_, title, page) in enumerate(toc):
        match = _PAGE_ID.fullmatch(title.strip())
        if match and 1 <= page <= page_count:
            groups[match["stem"].casefold()].append((i, page))
    ignored = set()
    for series in groups.values():
        destinations = [p for _, p in series]
        if len(series) >= max(3, .8 * page_count) and destinations == sorted(set(destinations)):
            ignored.update(i for i, _ in series)
    return [entry for i, entry in enumerate(toc) if i not in ignored]


def _bands(page, size):
    """Group fragments by baseline before assigning a folio to its own row."""
    result = []
    for line in sorted(page["lines"], key=lambda item: item["bbox"][3]):
        if line.get("_scan_margin"):
            continue
        if not result or abs(line["bbox"][3] - result[-1][0]["bbox"][3]) > line["size"] * .55:
            result.append([])
        result[-1].append(line)
    # Never discard a folio sharing its baseline with a contents title.
    def detached_label(row):
        line = row[0]
        return (len(row) == 1 and line["size"] <= size * 1.1 and _folio(line["text"])
                and (line["bbox"][3] < page["height"] * .08 or line["bbox"][1] > page["height"] * .94))

    return [sorted(row, key=lambda item: item["bbox"][0]) for row in result if not detached_label(row)]


def _key(title):
    # A part number may appear on its own line without the colon in the contents.
    text = " ".join(unicodedata.normalize("NFKC", title).casefold().split())
    text = re.sub(r"^(part\s+[ivxlcdm]+): ", r"\1 ", text)
    return re.sub(r"\s*[~—–]\s*", "—", text)


def _rows(page, body_size):
    bands = _bands(page, body_size)
    if not bands or len(bands[0]) != 1 or not CONTENTS_HEADING.fullmatch(bands[0][0]["text"].strip()):
        return None
    heading = bands[0][0]
    rows, pending = [], []
    for band in bands[1:]:
        last = band[-1]
        value = last["text"].strip()
        if pending and last["bbox"][3] - pending[-1]["bbox"][3] > 2.2 * body_size:
            return None
        if len(band) > 1 and last["bbox"][0] > page["width"] * .65 and (_folio(value) or value in _NARROW_MARKS):
            pending.extend(band[:-1])
            title = " ".join(part["text"].strip() for part in pending)
            if not any(ch.isalpha() for ch in title) or len(title) > 300:
                return None
            rows.append({"id": "", "source_page": page["number"], "type": "toc-entry",
                         "text": title, "page_label": value, "level": 1,
                         "_top": pending[0]["bbox"][1], "_bottom": last["bbox"][3]})
            pending = []
        else:
            if pending or band[0]["bbox"][0] > .65 * page["width"]:
                return None
            pending.extend(band)
    if pending or len(rows) < 3:
        return None
    return heading, rows


def _opening(info, body_size):
    """Collect only the prominent, isolated lines above the first body paragraph."""
    if info.get("contents_heading"):
        return None
    # Mixed scan resolutions can make body text larger than other pages' headings.
    sizes = [line["size"] for line in info["lines"] if len(line["text"]) >= 24
             and line["bbox"][2] - line["bbox"][0] >= info["width"] * .4]
    if len(sizes) >= 5:
        body_size = median(sizes)
    parts = []
    for band in _bands(info, body_size):
        top = min(line["bbox"][1] for line in band)
        if top > info["height"] * .5 or max(line["size"] for line in band) < body_size * 1.22:
            if parts and top - parts[-1]["bbox"][3] < body_size:
                return None
            break
        parts.extend(band)
    if not parts:
        return None
    title = " ".join(line["text"].strip() for line in parts)
    if len(title) > 300 or not any(ch.isalpha() for ch in title):
        return None
    return title, max(line["bbox"][3] for line in parts)


def _match(rows, openings, folios):
    """Require unique display text and corroboration by a second, ordered pair."""
    titles, damaged, observed = defaultdict(list), defaultdict(list), defaultdict(set)
    for number, (title, _) in openings.items():
        titles[_key(title)].append(number)
        if re.match(r"^[^\w\s][.)]\s+", title):
            damaged[_key(title.split(None, 1)[1])].append(number)
    for number, labels in folios.items():
        # A chart or table can have several unrelated numbers near a margin.
        if len(labels) == 1:
            observed[next(iter(labels))].add(number)
    groups = defaultdict(list)
    # A serif capital I may be read as a lowercase L in a part number.
    candidates = [re.sub(r"^(Part\s+)([Il]+)(?=:)", lambda m: m[1] + m[2].replace("l", "I"), row["text"])
                  for row in rows]
    counts = Counter(_key(title) for title in candidates)
    for row, title in zip(rows, candidates):
        key = _key(title)
        if counts[key] != 1:
            continue
        matches = titles.get(key, [])
        # When OCR returned punctuation instead of a number, require the
        # complete rest of the heading, plus independent numbering evidence.
        repaired = title != row["text"]
        if not matches and re.match(r"^\d+[.]\s+", title):
            matches = damaged.get(_key(title.split(".", 1)[1]), [])
            repaired = True
        if len(matches) != 1:
            continue
        n = matches[0]
        label = row["page_label"]
        folio = _folio("1" if label in _NARROW_MARKS else label)
        if (folios[n] and folios[n] != {folio}) or observed[folio] - {n}:
            continue
        style, printed = folio
        groups[style, n - printed].append((row, n, title, repaired or label in _NARROW_MARKS))
    supported = [(style, pairs) for (style, _), pairs in groups.items()
                 if sum(not repaired for _, _, _, repaired in pairs) >= 2
                 and all(a[1] < b[1] for a, b in zip(pairs, pairs[1:]))]
    offsets = Counter(style for style, _ in supported)
    for style, pairs in supported:
        if offsets[style] != 1:
            continue
        for row, n, title, _ in pairs:
            if "—" in openings[n][0]:
                title = title.replace("~", "—")
            row.update(target_page=n, text=title)
            if row["page_label"] in _NARROW_MARKS:
                row["page_label"] = "1"


def scan_sections(doc, pages, body_size):
    """Plan chapter starts before merging body paragraphs across PDF pages."""
    outline, contents = {}, {}
    scans = [p for p in pages if p.get("page_image") and (p.get("ocr") or p.get("renewed"))
             and not p.get("illustrated") and not p.get("ocr_failed")]
    toc_pages = [p for p in scans if p.get("contents_heading")]
    if not toc_pages or filter_page_bookmarks(doc.get_toc(), len(doc)):
        return outline, contents
    sheets = {}
    for page in toc_pages:
        n = page["number"]
        if doc[n - 1].get_links():
            continue
        parsed = _rows(page, body_size)
        if parsed:
            sheets[n] = parsed
    if not sheets:
        return outline, contents
    openings = {p["number"]: value for p in scans if (value := _opening(p, body_size))}
    folios = {p["number"]: _printed_folios(p, body_size) for p in scans if not p.get("contents_heading")}
    _match([r for _, rows in sheets.values() for r in rows], openings, folios)
    for n, (heading, rows) in sheets.items():
        linked = [row for row in rows if "target_page" in row]
        if len(linked) < 2 or any(row["page_label"] in _NARROW_MARKS for row in rows):
            continue
        blocks = [{"id": "", "type": "heading", "source_page": n, "level": 1, "text": heading["text"],
                   "_top": heading["bbox"][1], "_bottom": heading["bbox"][3]}]
        contents[n] = {"blocks": blocks + rows, "entries": len(rows), "linked": len(linked)}
        outline[n] = heading["text"]
        for row in linked:
            outline[row["target_page"]] = row["text"]
    for page in pages:
        n = page["number"]
        if n in outline and n in openings:
            page["scan_heading"] = (outline[n], *openings[n])
    return outline, contents


def restore_scan_heading(blocks, info):
    """Use one confirmed heading for split number, title and subtitle fragments."""
    title, raw, bottom = info["scan_heading"]
    end = 0
    while end < len(blocks) and blocks[end]["type"] in ("heading", "paragraph", "list-item"):
        if blocks[end].get("_bottom", float("inf")) > bottom + 1:
            break
        end += 1
    if not end:
        return blocks
    # The paragraph builder can reorder same-baseline fragments or consume
    # the detached number as a list marker. No other text may disappear.
    prefix = _key(" ".join(b["text"] for b in blocks[:end]))
    expected = _key(raw)
    if prefix != expected and sorted(prefix.split()) != sorted(expected.split()):
        marker = re.match(r"^(?:\d+|[^\w\s]+)[.)]\s+", raw)
        if not marker or not re.match(r"^\d+[.]\s+", title) or prefix != _key(raw[marker.end():]):
            return blocks
    return [{"id": "", "source_page": info["number"], "type": "heading", "level": 1, "text": title,
             "_top": blocks[0]["_top"], "_bottom": bottom}] + blocks[end:]
