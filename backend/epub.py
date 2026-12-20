"""Build semantic EPUB 3 books, then delegate Kobo transforms to kepubify."""
from __future__ import annotations

import mimetypes
import re
import subprocess
import tempfile
import unicodedata
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from PIL import Image

from backend.font_subset import subset_naskh
from backend.storage import epubcheck_paths, tool_path
from backend import export_assets, spreads

XHTML = "http://www.w3.org/1999/xhtml"
EPUB = "http://www.idpf.org/2007/ops"
OPF = "http://www.idpf.org/2007/opf"
_ARABIC = r"\u0600-\u06ff\u0750-\u077f\u0870-\u08ff\ufb50-\ufdff\ufe70-\ufefc"
ARABIC_SCRIPT = re.compile(rf"[{_ARABIC}][{_ARABIC}\u200c\u200d]*")


def is_rtl_language(language):
    """Use a BCP 47 script when supplied; language alone cannot identify Jawi.

    Script precedes region/variant/extension subtags. In particular, the Arabic
    numbering extension in en-u-nu-arab does not make English an RTL language.
    """
    parts = str(language or "").casefold().split("-")
    if not 2 <= len(parts[0]) <= 8 or not parts[0].isalpha():
        return False
    index = 1
    while index < len(parts) and index <= 3 and len(parts[index]) == 3 and parts[index].isalpha():
        index += 1  # Optional extended-language subtags precede the script.
    if index < len(parts) and len(parts[index]) == 4 and parts[index].isalpha():
        return parts[index] in {"arab", "hebr", "syrc", "thaa", "nkoo", "adlm", "rohg", "mand", "samr"}
    return parts[0] in {"ar", "ara", "arb", "fa", "fas", "per", "he", "heb", "iw", "ur", "urd",
                        "ps", "pus", "sd", "snd", "ug", "uig", "yi", "yid", "ji", "dv", "div", "syr", "ckb", "nqo",
                        "ks", "arc"}


def text_direction(text, default="rtl"):
    """Keep logical Unicode intact; give mixed-language blocks a base direction."""
    for char in str(text):
        direction = unicodedata.bidirectional(char)
        if direction in {"R", "AL"}:
            return "rtl"
        if direction == "L":
            return "ltr"
    return default


def xml_text(value):
    # PDF text can include characters forbidden by XML 1.0.
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value))
    return escape(value, quote=True)


def document(title, body, language="en", extra=""):
    direction = ' dir="rtl"' if is_rtl_language(language) else ''
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            f'<html xmlns="{XHTML}" xmlns:epub="{EPUB}" lang="{xml_text(language)}" xml:lang="{xml_text(language)}"{direction}>'
            f'<head><title>{xml_text(title)}</title><meta charset="utf-8"/>'
            f'<link rel="stylesheet" type="text/css" href="styles.css"/>{extra}</head><body>{body}</body></html>')


def linked_notes(blocks):
    """Editing can remove a note, replace its reference or split a chapter."""
    notes = {b["id"] for b in blocks if b["type"] == "footnote"}
    counts = Counter(
        r["note_id"] for b in blocks if b["type"] in ("paragraph", "heading", "quote", "list-item")
        and b.get("runs") and "".join(r["text"] for r in b["runs"]) == b["text"]
        for r in b["runs"] if r.get("superscript") and r.get("note_id") in notes
    )
    return {key for key, count in counts.items() if count == 1}


def _passage_text(value, *, direction=None):
    """Choose a face for embedded script without changing the bidi context."""
    escaped = xml_text(value)
    if (direction or text_direction(value, "ltr")) == "rtl":
        return escaped  # The whole passage already uses Naskh.
    # Some ebook engines ignore unicode-range. Limit the face explicitly so
    # Latin letters, digits and punctuation keep the chosen book typeface.
    return ARABIC_SCRIPT.sub(r'<span class="naskh">\g<0></span>', escaped)


def inline(block, note_ids=(), *, direction=None):
    runs = block.get("runs")
    if runs and "".join(r.get("text", "") for r in runs) == block.get("text", ""):
        result = []
        direction = direction or text_direction(block.get("text", ""), "ltr")
        for run in runs:
            text = _passage_text(run.get("text", ""), direction=direction)
            if run.get("italic"):
                text = f"<em>{text}</em>"
            if run.get("bold"):
                text = f"<strong>{text}</strong>"
            if run.get("superscript"):
                text = f"<sup>{text}</sup>"
                if run.get("note_id") in note_ids:
                    target = xml_text(run["note_id"])
                    text = f'<a epub:type="noteref" id="ref-{target}" href="#{target}">{text}</a>'
            result.append(text)
        return "".join(result)
    return _passage_text(block.get("text", ""), direction=direction)


def _note_return(block, target):
    """Use the printed number even when it crosses inline style boundaries."""
    value = block["text"]
    marker = re.match(r"\d+\b", value)
    if not marker:
        return f'<a href="#ref-{target}" aria-label="Back to reference ↩">↩</a> {inline(block)}'

    # Split the source before rendering so that every tag stays balanced and
    # the punctuation and space after the number remain outside the link.
    label = marker[0]
    runs = block.get("runs") or []
    before, after = [], []
    if "".join(r.get("text", "") for r in runs) == value:
        left = len(label)
        for run in runs:
            part = run["text"]
            if left and part:
                before.append(dict(run, text=part[:left]))
            if part[left:]:
                after.append(dict(run, text=part[left:]))
            left = max(0, left - len(part))
    direction = text_direction(value, "ltr")
    number = inline(dict(text=label, runs=before), direction=direction)
    rest = inline(dict(text=value[len(label):], runs=after), direction=direction)
    return f'<a href="#ref-{target}" aria-label="Back to reference {label}">{number}</a>{rest}'


# A reading notebook pairs each excerpt with the reader's own text. Keep
# the distinction visible in monochrome and under user-selected colors.
_NOTEBOOK_CSS = """
h1 { margin: .85em 0 .55em; font-size: 1.55em; }
h2 { border-top: 1px solid; padding-top: .6em; margin: 1.5em 0 .8em; font-size: .95em; font-weight: bold; }
blockquote { margin: .7em 0; }
blockquote p { border-left: .16em solid; padding: 0 .85em; }
blockquote p[dir="rtl"] { border-left: 0; border-right: .16em solid; }
"""


def book_css(settings, language="en", *, mixed=False):
    rtl = is_rtl_language(language)
    spacing = settings.get("paragraph_spacing", "indented")
    indent, margin = ("1.3em", "0") if spacing == "indented" else ("0", "0.65em")
    family = "sans-serif" if settings.get("font_family") == "sans-serif" else "serif"
    alignment = "left" if settings.get("alignment") == "left" else "justify"
    if (rtl or mixed) and alignment == "left":
        alignment = "start"
    heading_alignment = "start" if rtl or mixed else "left"
    start_side = "right" if rtl else "left"
    reset_padding = "padding-left: 0; " if rtl else ""
    height = max(1.1, min(2.2, float(settings.get("line_height", 1.55))))
    # Some readers justify RTL paragraphs but put the last line on the left.
    # Prefer a consistent reading edge unless final-line alignment is supported.
    rtl_alignment = """
p[dir="rtl"] { text-align: start; }
@supports (text-align-last: right) {
  p[dir="rtl"] { text-align: justify; text-align-last: right; }
}
""" if (rtl or mixed) and alignment == "justify" else ""
    if mixed:
        rtl_alignment += """
.index-entry[dir="rtl"] { padding-left: 0; padding-right: 1em; }
ul li[dir="rtl"] { margin-right: 1.4em; }
"""
    return f"""@charset "UTF-8";
html {{ margin: 0; padding: 0; }}
body {{ margin: 0 3%; padding: 0; font-family: {family}; line-height: {height}; }}
p {{ margin: 0 0 {margin}; text-indent: {indent}; text-align: {alignment}; orphans: 2; widows: 2; }}
h1, h2, h3, h4, h5, h6 {{ text-align: {heading_alignment}; text-indent: 0; line-height: 1.25; font-weight: normal; page-break-after: avoid; break-after: avoid; }}
h1 {{ margin: 2em 0 1.5em; font-size: 1.8em; }}
h2 {{ margin: 1.4em 0 0.7em; font-size: 1.35em; }}
h3, h4, h5, h6 {{ margin: 1.2em 0 0.5em; font-size: 1.1em; }}
h1 + p, h2 + p, h3 + p, figure + p, blockquote + p {{ text-indent: 0; }}
figure {{ display: block; margin: 1.2em 0; text-align: center; page-break-inside: avoid; }}
img {{ max-width: 100%; max-height: 95vh; width: auto; height: auto; object-fit: contain; }}
figcaption {{ display: block; font-size: 0.85em; text-align: center; margin-top: 0.4em; }}
.plate img {{ max-height: 60vh; }}
.chapter-mark {{ margin: .6em auto; page-break-after: avoid; break-after: avoid; }}
.chapter-mark img {{ max-height: 5em; max-width: 40%; }}
.chapter-mark + h1 {{ margin-top: .3em; }}
.footnote {{ display: block; margin-top: 1em; font-size: .9em; }}
.footnote p {{ text-indent: 0; text-align: start; }}
.publisher-mark {{ display: block; float: none; clear: both; margin-top: 1.4em; margin-bottom: 1.4em; }}
.publisher-mark img {{ width: 60%; max-width: 12em; height: auto; }}
blockquote {{ margin: 1em 5%; }}
blockquote p {{ text-indent: 0; }}
ul {{ {reset_padding}padding-{start_side}: 1.4em; }}
li {{ margin-bottom: 0.35em; }}
sup {{ font-size: 0.75em; line-height: 0; vertical-align: super; }}
nav ol {{ list-style-type: none; {reset_padding}padding-{start_side}: 1em; }}
nav li {{ margin: 0.6em 0; }}
a {{ color: inherit; }}
.print-contents {{ list-style: none; padding: 0; margin: 1em 0; }}
.toc-entry {{ text-indent: 0; text-align: start; margin: 0 0 .8em; break-inside: avoid; page-break-inside: avoid; }}
.toc-row {{ display: block; text-decoration: none; }}
.toc-title {{ display: inline; }}
.toc-page {{ display: inline; font-size: .9em; white-space: nowrap; }}
.index-entry {{ text-indent: -1em; padding-{start_side}: 1em; text-align: start; margin: 0 0 .15em; break-inside: avoid; page-break-inside: avoid; }}
""" + rtl_alignment


def page_edition(chapters):
    """Only complete sheets and user-approved spread halves qualify."""
    return all(spreads.is_sheet(b) for chapter in chapters for b in chapter["blocks"])


PAGE_CSS = """@page { margin: 0; }
html, body, #book-columns, #book-inner, .koboSpan, section {
  margin: 0; padding: 0; width: 100%; height: 100%; display: block; line-height: 0; text-align: center;
}
section, section .koboSpan { display: flex; align-items: center; justify-content: center; text-align: center; }
img { width: 100%; max-height: 100%; height: auto; object-fit: contain; vertical-align: middle; }
"""


def page_document(title, language, image, path, alt, page=None):
    """One XHTML viewport per sheet, including varying portrait and landscape pages."""
    with Image.open(path) as source:
        width, height = source.size
    viewport = f'<meta name="viewport" content="width={width}, height={height}"/>'
    attributes = 'epub:type="cover"' if page is None else f'epub:type="chapter" id="page-{page}"'
    body = f'<section {attributes}><img src="{image}" alt="{xml_text(alt)}"/></section>'
    return document(title, body, language, viewport)


def needs_heading(blocks, title):
    image_only = bool(blocks) and all(b["type"] == "image" for b in blocks)
    normalized_title = " ".join(title.split()).casefold()
    has_opening_heading = (bool(blocks) and blocks[0]["type"] == "heading") or any(
        block["type"] == "heading" and " ".join(block.get("text", "").split()).casefold() == normalized_title
        for block in blocks[:4])
    if (len(blocks) >= 2 and blocks[0].get("image_role") == "chapter-mark"
            and blocks[1]["type"] == "heading"):
        has_opening_heading = True
    return not has_opening_heading and not image_only


def _reading_text(chapters):
    for chapter in chapters:
        yield chapter["title"]
        for block in chapter["blocks"]:
            yield block.get("text", "")
            if block.get("page_label"):
                yield block["page_label"]


def font_bytes(book, source, quality):
    if quality == "original":
        return source.read_bytes()

    def texts():
        yield from _reading_text(book["chapters"])
        for key in ("title", "author", "description"):
            yield book["metadata"].get(key) or ""
        for chapter in book["chapters"]:
            for block in chapter["blocks"]:
                if block.get("alt"):
                    yield block["alt"]

    return subset_naskh(source, texts())


def publication_files(book, directory: Path):
    """Build the reading documents once. Large assets stay on disk until needed."""
    metadata = book["metadata"]
    language = metadata.get("language", "en")
    rtl = is_rtl_language(language)
    direction = ' dir="rtl"' if rtl else ''
    page_direction = book["settings"].get("page_direction", "auto")
    if page_direction == "auto":
        page_direction = book.get("page_progression") or ("rtl" if rtl else "ltr")
    progression = f' page-progression-direction="{page_direction}"' if page_direction == "rtl" or rtl else ''
    # A quoted paragraph may run opposite to the binding. Leave ordinary
    # Latin markup alone and inherit the enclosing direction for bare numbers.
    def text_dir(text, parent_rtl=rtl):
        base = text_direction(text, "rtl" if parent_rtl else "ltr")
        return f' dir="{base}"' if parent_rtl or base == "rtl" else ''

    chapters = book.get("chapters", [])
    if not chapters or not any(ch.get("blocks") for ch in chapters):
        raise ValueError("This book has no content to export. Reprocess it or add content first.")
    chapters = spreads.ordered(chapters, page_direction)
    fixed = page_edition(chapters)
    layout = ('<meta property="rendition:layout">pre-paginated</meta>'
              '<meta property="rendition:spread">none</meta>' if fixed else
              '<meta property="rendition:layout">reflowable</meta>')
    mixed = not fixed and not rtl and any(text_direction(s, "ltr") == "rtl" for s in _reading_text(chapters))
    files = {"EPUB/styles.css": PAGE_CSS if fixed else book_css(book["settings"], language, mixed=mixed)}
    manifest = [('css', 'styles.css', 'text/css', '')]
    if book.get("publication_type") == "notebook":
        files["EPUB/styles.css"] += _NOTEBOOK_CSS
    # Font coverage is independent of a paragraph's first strong letter.
    if not fixed and any(ARABIC_SCRIPT.search(s) for s in _reading_text(chapters)):
        public = Path(__file__).resolve().parents[1] / "frontend/public"
        font = "fonts/NotoNaskhArabic-Regular.otf"
        files["EPUB/" + font] = public / font
        manifest.append(("naskh", font, "font/otf", ""))
        license_text = (public / "licenses/noto-naskh-arabic-OFL.txt").read_text(encoding="utf-8")
        fallback = "sans-serif" if book["settings"].get("font_family") == "sans-serif" else "serif"
        files["EPUB/styles.css"] += (
            f'\n/* {license_text} */\n'
            f'@font-face {{ font-family: "Iqra Naskh"; src: url("{font}") format("opentype"); }}\n'
            f'[dir="rtl"], .naskh {{ font-family: "Iqra Naskh", {fallback}; letter-spacing: normal; hyphens: none; }}\n'
            f'[dir="ltr"] {{ font-family: {fallback}; }}\n')
    spine = []
    pages = {}
    nav_items = []
    assets = directory / "assets"
    images = {}
    catalog = export_assets.ImageCatalog(book, directory)
    cover = assets / "cover.jpg"
    selected_cover = book.get("cover", {})
    online_cover = selected_cover.get("source") in {"openlibrary", "google", "upload"}
    if online_cover and not cover.is_file():
        raise ValueError("Your selected cover image is missing. Choose it again or restore the PDF cover before exporting.")
    has_cover = (online_cover or book["settings"].get("cover_page") is not None) and cover.is_file()
    # Use the cover document for exactly one opening PDF sheet. An interior
    # illustration used as a cover must still appear at its reading position.
    cover_page = book["settings"].get("cover_page")
    opening = next(i for i, c in enumerate(chapters) if c["blocks"])
    first = chapters[opening]["blocks"][0]
    if (has_cover and not online_cover and first["type"] == "image" and not first.get("text")
            and first["source_page"] == cover_page and first.get("src") == f"page-{cover_page}.jpg"):
        rest = chapters[opening]["blocks"][1:]
        if rest:
            chapters[opening] = dict(chapters[opening], blocks=rest)
        elif any(c["blocks"] for c in chapters[opening + 1:]):
            chapters.pop(opening)
        else:
            # A single sheet is its own cover and reading page.
            has_cover = False

    def add_image(name, is_cover=False):
        name = catalog.resolve(name)
        if name in images:
            return images[name]
        source = assets / name
        target = f"images/{name}"
        # A graphic novel can contain hundreds of full-resolution pages.
        files[f"EPUB/{target}"] = source
        manifest.append((f"image-{len(images)}", target, mimetypes.guess_type(name)[0] or "image/jpeg", "cover-image" if is_cover else ""))
        images[name] = target
        return target

    if has_cover:
        target = add_image("cover.jpg", True)
        if fixed:
            files["EPUB/cover.xhtml"] = page_document(metadata["title"], language, target, cover, metadata["title"] + " cover")
        else:
            # Isolate the cover from prose margins and line height. An inline
            # image plus font descent can otherwise force an empty first page.
            cover_body = (f'<section class="cover" epub:type="cover"><img src="{target}" '
                          f'alt="{xml_text(metadata["title"])} cover"/></section>')
            files["EPUB/cover.xhtml"] = document(metadata["title"], cover_body, language,
                                                  f'<style type="text/css">{PAGE_CSS}</style>')
        manifest.append(("cover-page", "cover.xhtml", "application/xhtml+xml", ""))
        spine.append("cover-page")

    # Resolve forward links only to pages actually included in the reading spine.
    # A selected page range may omit the destination; retain its printed label.
    if fixed:
        for chapter in chapters:
            for offset, block in enumerate(chapter["blocks"]):
                page = block["source_page"]
                item = f"sheet-{len(spine) + 1}"
                filename = item + ".xhtml"
                if offset == 0:
                    nav_items.append((chapter["title"], filename))
                pages.setdefault(page, f"{filename}#page-{page}")
                image = add_image(block["src"], not has_cover and page == book["settings"].get("cover_page"))
                files["EPUB/" + filename] = page_document(
                    chapter["title"], language, image, assets / block["src"],
                    block.get("alt") or f"Original PDF page {page}", page)
                manifest.append((item, filename, "application/xhtml+xml", ""))
                spine.append(item)
        # The chapter navigation above points to each section's first sheet.
        chapters = []
    for index, chapter in enumerate(chapters):
        for block in chapter.get("blocks", []):
            page = block["source_page"]
            pages.setdefault(page, f"chapter-{index + 1}.xhtml#page-{page}")
    # A source page can live entirely in a paragraph begun on an earlier page.
    # Prefer its own block when present and otherwise link to the joined text.
    for chapter in chapters:
        for block in chapter["blocks"]:
            start = block["source_page"]
            for page in range(start + 1, block.get("source_end_page", start) + 1):
                pages.setdefault(page, pages[start])
    marked_pages = set()
    for index, chapter in enumerate(chapters):
        filename = f"chapter-{index + 1}.xhtml"
        title = chapter["title"]
        nav_items.append((title, filename))
        blocks = chapter.get("blocks", [])
        note_ids = linked_notes(blocks)
        # A standalone facsimile page should not gain an invented heading above it.
        body = [f'<section epub:type="chapter" id="chapter-{index + 1}">']
        if needs_heading(blocks, title):
            body.append(f"<h1{text_dir(title)}>{_passage_text(title)}</h1>")
        in_list = None
        for block in blocks:
            kind = block["type"]
            page = block["source_page"]
            block_direction = text_dir(block.get("text", ""))
            if kind in ("toc-entry", "index-entry"):
                # Preserve the right-hand hierarchy in RTL books even for
                # Latin titles. LTR books can also contain full RTL rows.
                row_direction = "" if rtl else block_direction
                row_rtl = rtl or bool(row_direction)
                level = max(1, min(6, block.get("level") or 1))
                side = "right" if row_rtl else "left"
                row_style = f'{row_direction} style="margin-{side}: {level - 1}em"'
            # A hidden anchor has no layout position. Attach the empty semantic
            # marker to the first line of the actual target, including inside li.
            list_tag = "ul" if kind == "list-item" else "ol" if kind == "toc-entry" else None
            if in_list and (list_tag != in_list or page not in marked_pages):
                body.append(f"</{in_list}>")
                in_list = None
            page_mark = ""
            if page not in marked_pages:
                anchor = f"page-{page}"
                marked_pages.add(page)
                page_mark = f'<span id="{anchor}" class="pagebreak" epub:type="pagebreak" role="doc-pagebreak" aria-label="{page}"/>'
            if list_tag and not in_list:
                body.append('<ol class="print-contents">' if list_tag == "ol" else "<ul>")
                in_list = list_tag
            if kind == "image":
                source = add_image(block["src"])
                alt = block.get("alt") or f"Illustration from source page {page}"
                role = block.get("image_role")
                style = f' class="{role}"' if role in ("publisher-mark", "chapter-mark") else ""
                caption = ""
                if block.get("text"):
                    style = ' class="plate"'
                    caption = f'<figcaption{block_direction}>{inline(block)}</figcaption>'
                body.append(f'<figure{style}>{page_mark}<img src="{source}" alt="{xml_text(alt)}"/>{caption}</figure>')
            elif kind == "footnote":
                target = xml_text(block["id"])
                if block["id"] in note_ids:
                    text = _note_return(block, target)
                    body.append(f'<aside class="footnote" epub:type="footnote" id="{target}"><p{block_direction}>{page_mark}{text}</p></aside>')
                else:
                    body.append(f'<aside class="footnote"><p{block_direction}>{page_mark}{inline(block)}</p></aside>')
            elif kind == "heading":
                level = max(1, min(6, block.get("level") or 2))
                body.append(f"<h{level}{block_direction}>{page_mark}{inline(block, note_ids)}</h{level}>")
            elif kind == "quote":
                body.append(f"<blockquote><p{block_direction}>{page_mark}{inline(block, note_ids)}</p></blockquote>")
            elif kind == "list-item":
                body.append(f"<li{block_direction}>{page_mark}{inline(block, note_ids)}</li>")
            elif kind == "toc-entry":
                label = (f'<span class="toc-page"{text_dir(block["page_label"], row_rtl)}>&#160;&#160;{_passage_text(block["page_label"])}</span>'
                         if block.get("page_label") else "")
                row = f'<span class="toc-title"{block_direction}>{inline(block)}</span>{label}'
                target = pages.get(block.get("target_page"))
                row = (f'<a class="toc-row" href="{target}">{row}</a>' if target
                       else f'<span class="toc-row">{row}</span>')
                body.append(f'<li class="toc-entry"{row_style}>{page_mark}{row}</li>')
            elif kind == "index-entry":
                content = f'<span{block_direction}>{inline(block)}</span>' if rtl else inline(block)
                body.append(f'<p class="index-entry"{row_style}>{page_mark}{content}</p>')
            else:
                body.append(f"<p{block_direction}>{page_mark}{inline(block, note_ids)}</p>")
        if in_list:
            body.append(f"</{in_list}>")
        body.append("</section>")
        files[f"EPUB/{filename}"] = document(title, "".join(body), language)
        manifest.append((f"chapter-{index + 1}", filename, "application/xhtml+xml", ""))
        spine.append(f"chapter-{index + 1}")

    nav_text = xml_text if fixed else _passage_text
    toc = ''.join(f'<li><a href="{url}"{text_dir(title)}>{nav_text(title)}</a></li>' for title, url in nav_items)
    page_list = ''.join(f'<li><a href="{url}">{page}</a></li>' for page, url in sorted(pages.items()))
    nav_ui = ' lang="en" xml:lang="en" dir="ltr"' if rtl else ''
    landmarks = ((f'<li><a epub:type="cover" href="cover.xhtml"{nav_ui}>Cover</a></li>') if has_cover else '')
    landmarks += f'<li><a epub:type="bodymatter" href="{nav_items[0][1]}"{nav_ui}>Start reading</a></li>'
    nav = f'<nav epub:type="toc" id="toc"><h1{nav_ui}>Contents</h1><ol>{toc}</ol></nav><nav epub:type="page-list" hidden="hidden"><h2{nav_ui}>Source pages</h2><ol>{page_list}</ol></nav><nav epub:type="landmarks" hidden="hidden"><h2{nav_ui}>Guide</h2><ol>{landmarks}</ol></nav>'
    files["EPUB/nav.xhtml"] = document("Contents", nav, language)
    manifest.append(("nav", "nav.xhtml", "application/xhtml+xml", "nav"))
    uid = f"urn:uuid:{uuid.UUID(book['id'])}"
    ncx_points = ''.join(f'<navPoint id="nav-{i}" playOrder="{i}"><navLabel><text>{xml_text(title)}</text></navLabel><content src="{url}"/></navPoint>' for i, (title, url) in enumerate(nav_items, 1))
    files["EPUB/toc.ncx"] = f'<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/><meta name="dtb:depth" content="1"/><meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head><docTitle><text>{xml_text(metadata["title"])}</text></docTitle><navMap>{ncx_points}</navMap></ncx>'
    manifest.append(("ncx", "toc.ncx", "application/x-dtbncx+xml", ""))
    manifest_xml = ''.join(f'<item id="{id_}" href="{url}" media-type="{mime}"' + (f' properties="{properties}"' if properties else '') + '/>' for id_, url, mime, properties in manifest)
    spine_xml = ''.join(f'<itemref idref="{item}"/>' for item in spine)
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    author = ''
    if metadata.get("author"):
        credit = book.get("metadata_detection", {}).get("author", {})
        role = "aut"
        if credit.get("value") == metadata["author"]:
            role = {"editor": "edt", "compiler": "com"}.get(credit.get("role"), "aut")
        author = (f'<dc:creator id="creator"{text_dir(metadata["author"])}>{xml_text(metadata["author"])}</dc:creator>'
                  f'<meta refines="#creator" property="role" scheme="marc:relators">{role}</meta>')
    description = f'<dc:description{text_dir(metadata["description"])}>{xml_text(metadata["description"])}</dc:description>' if metadata.get("description") else ''
    files["EPUB/package.opf"] = f'<?xml version="1.0" encoding="utf-8"?><package xmlns="{OPF}" version="3.0" unique-identifier="book-id" xml:lang="{xml_text(language)}"{direction}><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="book-id">{uid}</dc:identifier><dc:title{text_dir(metadata["title"])}>{xml_text(metadata["title"])}</dc:title><dc:language>{xml_text(language)}</dc:language>{author}{description}<meta property="dcterms:modified">{modified}</meta>{layout}</metadata><manifest>{manifest_xml}</manifest><spine toc="ncx"{progression}>{spine_xml}</spine></package>'
    files["META-INF/container.xml"] = '<?xml version="1.0" encoding="utf-8"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
    return files


def build_epub(book, directory: Path, output: Path):
    files = publication_files(book, directory)
    quality = book["settings"].get("export_quality", "balanced")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for filename, content in files.items():
            if filename.startswith("EPUB/images/"):
                preset = export_assets.image_quality(book, content.name, quality)
                data = export_assets.payload(content, preset)
                if data is None:
                    archive.write(content, filename, compress_type=zipfile.ZIP_STORED)
                else:
                    archive.writestr(filename, data, compress_type=zipfile.ZIP_STORED)
            elif filename.startswith("EPUB/fonts/"):
                archive.writestr(filename, font_bytes(book, content, quality), compress_type=zipfile.ZIP_STORED)
            else:
                archive.writestr(filename, content)
    return output


def validate_structure(path: Path):
    errors = []
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if members[0].filename != "mimetype" or members[0].compress_type != zipfile.ZIP_STORED or archive.read("mimetype") != b"application/epub+zip":
                errors.append("EPUB mimetype must be first, uncompressed, and correct.")
            names = set(archive.namelist())
            if len(names) != len(members):
                errors.append("Duplicate archive entries.")
            roots = {}
            ids = {}
            for name in names:
                if name.endswith((".xml", ".opf", ".xhtml", ".ncx")):
                    root = ET.fromstring(archive.read(name))
                    roots[name] = root
                    all_ids = [e.attrib["id"] for e in root.iter() if "id" in e.attrib]
                    ids[name] = set(all_ids)
                    if len(all_ids) != len(ids[name]):
                        errors.append(f"Duplicate IDs in {name}.")
            container = roots["META-INF/container.xml"]
            package_path = next(e.attrib["full-path"] for e in container.iter() if e.tag.endswith("rootfile"))
            package = roots[package_path]
            manifest = {e.attrib["id"]: e for e in package.findall(f"{{{OPF}}}manifest/{{{OPF}}}item")}
            if not any("nav" in e.attrib.get("properties", "").split() for e in manifest.values()):
                errors.append("Missing EPUB navigation document.")
            for item in package.findall(f"{{{OPF}}}spine/{{{OPF}}}itemref"):
                if item.attrib["idref"] not in manifest:
                    errors.append("Spine references a missing item.")
            import posixpath
            for name, root in roots.items():
                for element in root.iter():
                    for attribute in ("href", "src"):
                        if attribute not in element.attrib:
                            continue
                        link = urlsplit(element.attrib[attribute])
                        if link.scheme or link.netloc:
                            errors.append(f"External resource in {name}.")
                            continue
                        target = posixpath.normpath(str(PurePosixPath(name).parent / unquote(link.path))) if link.path else name
                        if target not in names:
                            errors.append(f"Missing resource {target}.")
                        elif link.fragment and target in ids and unquote(link.fragment) not in ids[target]:
                            errors.append(f"Broken link in {name}.")
            if archive.testzip():
                errors.append("Corrupt archive member.")
    except (ValueError, KeyError, IndexError, StopIteration, ET.ParseError, zipfile.BadZipFile) as exc:
        errors.append(f"Invalid EPUB structure: {exc}")
    return errors


def validate_epub(path: Path):
    errors = validate_structure(path)
    if errors:
        return {"status": "failed", "engine": "Structural checks", "messages": errors}
    paths = epubcheck_paths()
    if not paths:
        return {"status": "passed", "engine": "Structural checks", "messages": ["Archive, XML, navigation and internal links passed. EPUBCheck is not installed; full standards validation was not run."]}
    java, jar = paths
    try:
        result = subprocess.run([java, "-Xmx512m", "-jar", jar, str(path)], capture_output=True, text=True, timeout=180)
        output = (result.stdout + "\n" + result.stderr).strip()
        messages = [line.replace(str(path), path.name) for line in output.splitlines() if line.strip()]
        return {"status": "passed" if result.returncode == 0 else "failed", "engine": "EPUBCheck", "messages": messages[-30:] or ["EPUBCheck completed."]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "engine": "EPUBCheck", "messages": [f"Could not complete standards validation: {exc}"]}


def build_kepub(epub: Path, output: Path, report=None):
    binary = tool_path("kepubify")
    if not binary:
        raise ValueError("KEPUB conversion needs kepubify. Run python scripts/bootstrap_tools.py, then try again.")
    with tempfile.TemporaryDirectory(prefix="kepub-", dir=str(output.parent)) as temporary:
        target = Path(temporary) / "converted.kepub.epub"
        result = subprocess.run([binary, "--output", str(target), str(epub)], capture_output=True, text=True, timeout=180)
        if result.returncode != 0 or not target.is_file():
            raise ValueError("KEPUB conversion failed: " + (result.stderr or result.stdout)[-1500:])
        # kepubify 4.0.4 can add a layout-fix title page with an empty XHTML
        # <title> for books without artwork. Keep its Kobo layout fix, but give
        # that document a valid title before running the unchanged validator.
        patched = Path(temporary) / "titled.kepub.epub"
        with zipfile.ZipFile(target) as source, zipfile.ZipFile(patched, "w") as destination:
            for member in source.infolist():
                data = source.read(member.filename)
                if member.filename.endswith("kepubify-titlepage-dummy.xhtml"):
                    data = re.sub(rb"<title(?:\s[^>]*)?>\s*</title>|<title\s*/>", b"<title>Title page</title>", data, count=1)
                destination.writestr(member, data)
        patched.replace(target)
        validation = validate_epub(target)
        if report is not None:
            report.update(validation)
        if validation["status"] != "passed":
            raise ValueError("KEPUB output failed validation: " + "; ".join(validation["messages"]))
        with zipfile.ZipFile(target) as archive:
            xhtml = [archive.read(n) for n in archive.namelist() if n.endswith(".xhtml")]
            if not any(b"koboSpan" in data for data in xhtml):
                raise ValueError("Required KEPUB reading-position spans are missing from the converted book.")
        target.replace(output)
    return output
