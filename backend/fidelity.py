"""Compare a newly validated reading spine to the editor's saved content."""
from __future__ import annotations

from collections import Counter
from html import unescape
from itertools import zip_longest
from typing import NamedTuple, Optional
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from PIL import Image

from . import block_semantics, epub, export_assets, inline_styles, reading_positions, spreads


class Mismatch(ValueError):
    """Report positions only. Book text and working paths stay out of the report."""


class _Document(NamedTuple):
    blocks: list
    title: str
    starts_chapter: bool
    heading: Optional[str] = None


def _normalized(text):
    return " ".join(text.split())


def _saved(text):
    # Use the exporter's XML character policy, never its generated HTML.
    return _normalized(unescape(epub.xml_text(text)))


def _page_direction(book):
    direction = book["settings"].get("page_direction", "auto")
    if direction == "auto":
        rtl = epub.is_rtl_language(book["metadata"].get("language", "en"))
        direction = book.get("page_progression") or ("rtl" if rtl else "ltr")
    return direction


def _documents(book, directory):
    """Expected content in reading order. Account for the cover without discarding art."""
    settings = book["settings"]
    chapters = spreads.ordered(book["chapters"], _page_direction(book))
    fixed = epub.page_edition(chapters)
    cover_page = settings.get("cover_page")
    external = book.get("cover", {}).get("source") in ("upload", "google", "openlibrary")
    first = next(b for c in chapters for b in c["blocks"])
    opening = (not external and first["type"] == "image" and not first.get("text")
               and first["source_page"] == cover_page and first.get("src") == f"page-{cover_page}.jpg")
    has_cover = external or (cover_page is not None and (directory / "assets/cover.jpg").is_file())
    other_content = sum(len(c["blocks"]) for c in chapters) > 1
    consume = opening and has_cover and other_content
    if has_cover and (not opening or other_content):
        title = book["metadata"]["title"]
        yield _Document([dict(type="image", src="cover.jpg", alt=title + " cover")], title, False)
    for chapter in chapters:
        blocks = chapter["blocks"]
        if consume and blocks:
            blocks = blocks[1:]
            consume = False
            if not blocks:
                continue
        title = chapter["title"]
        if fixed:
            for index, block in enumerate(blocks):
                yield _Document([block], title, index == 0)
        else:
            yield _Document(blocks, title, True, title if epub.needs_heading(blocks, title) else None)


def _page_targets(order, documents, fixed):
    """Match each saved source page to its first reading document, excluding the cover."""
    targets = {}
    continuations = []
    for name, document in zip(order, documents):
        for block in document.blocks:
            page = block.get("source_page")
            if page:
                targets.setdefault(page, f"{name}#page-{page}")
                if not fixed and block.get("source_end_page", page) > page:
                    continuations.append((page, block["source_end_page"]))
    # A continuation aliases the original block only when no block starts
    # on that page. A destination excluded by a page range stays unlinked.
    for start, end in continuations:
        for page in range(start + 1, end + 1):
            targets.setdefault(page, targets[start])
    return targets


def _references(block):
    """Only intact runs in supported reading blocks can own a footnote."""
    if block["type"] in ("heading", "paragraph", "quote", "list-item"):
        runs = block.get("runs") or []
        if runs and "".join(r["text"] for r in runs) == block["text"]:
            for run in runs:
                if run.get("superscript") and run.get("note_id"):
                    yield run["note_id"], _saved(run["text"])


def _expected(blocks, heading, targets):
    counts = Counter(key for b in blocks for key, _ in _references(b))
    paired = {b["id"] for b in blocks if b["type"] == "footnote" and counts[b["id"]] == 1}
    if heading is not None:
        yield "heading", (_saved(heading), [])
    for block in blocks:
        kind = block["type"]
        value = _saved(block.get("text", ""))
        styles = inline_styles.saved(block, _saved)
        if kind == "image":
            yield "image", "images/" + block["src"]
            yield "description", _saved(block.get("alt") or "")
            if value:
                yield "caption", (value, styles)
        elif kind == "toc-entry":
            href = targets.get(block.get("target_page"))
            yield "contents", (value, _saved(block.get("page_label") or ""), [href] if href else [], styles)
        elif kind in ("heading", "list-item", "index-entry"):
            yield kind, (value, styles)
        else:
            if kind == "footnote":
                key = block["id"]
                yield "return", (key, [f"#ref-{key}"]) if key in paired else (None, [])
            yield "text", (value, styles)
        for key, marker in _references(block):
            if key in paired:
                yield "reference", (f"ref-{key}", f"#{key}", "noteref", marker)


def _text(element):
    return _normalized("".join(element.itertext())) if element is not None else ""


def _check_metadata(package, book):
    saved = book["metadata"]
    language = saved.get("language", "en")
    author = saved.get("author") or ""
    base = "rtl" if epub.is_rtl_language(language) else "ltr"
    if package.get("{http://www.w3.org/XML/1998/namespace}lang") != language or package.get("dir", "ltr") != base:
        raise Mismatch("The package language or text direction changed.")
    # The page-turn direction can override both the book language and the PDF.
    # A left-to-right override in a right-to-left book must stay explicit.
    spine = package.find("{*}spine")
    if spine.get("page-progression-direction", "ltr" if base == "ltr" else None) != _page_direction(book):
        raise Mismatch("The page-turn direction changed.")

    metadata = package.find("{*}metadata")
    dc = "{http://purl.org/dc/elements/1.1/}"
    for field, value in (("title", saved["title"]), ("language", language), ("creator", author)):
        nodes = metadata.findall(dc + field)
        if [_text(n) for n in nodes] != ([_saved(value)] if value else []):
            raise Mismatch(f"The package {field} changed.")
        if nodes and field != "language" and nodes[0].get("dir", base) != epub.text_direction(value, base):
            raise Mismatch(f"The package {field} direction changed.")

    roles = metadata.findall('{*}meta[@property="role"]')
    if not author:
        if roles:
            raise Mismatch("An uncredited book gained a creator role.")
        return
    # An old suggestion no longer owns the credit after a manual name change.
    credit = book.get("metadata_detection", {}).get("author", {})
    role = credit.get("role") if credit.get("value") == author else None
    expected = {"editor": "edt", "compiler": "com"}.get(role, "aut")
    owner = metadata.find(dc + "creator").get("id")
    if (not owner or len(roles) != 1 or roles[0].get("refines") != f"#{owner}"
            or roles[0].get("scheme") != "marc:relators" or _text(roles[0]) != expected):
        raise Mismatch("The creator role changed.")


def _check_navigation(archive, package, manifest, order, documents, title):
    # Repeated chapter titles and multiple chapters on one PDF page are both
    # valid. The ordered spine owns these destinations, never the page list.
    starts = [(_saved(doc.title), name) for doc, name in zip(documents, order) if doc.starts_chapter]
    navigation = [item.get("href") for item in package.find("{*}manifest")
                  if "nav" in item.get("properties", "").split()]
    if navigation != ["nav.xhtml"] or manifest.get(package.find("{*}spine").get("toc")) != "toc.ncx":
        raise Mismatch("The chapter navigation files changed.")
    nav = ET.fromstring(archive.read("EPUB/nav.xhtml"))
    menus = [n for n in nav.findall(".//{*}nav") if n.get(reading_positions.ROLE) == "toc"]
    if len(menus) != 1 or [(_text(a), a.get("href")) for a in menus[0].findall(".//{*}a")] != starts:
        raise Mismatch("The chapter titles or destinations changed.")
    ncx = ET.fromstring(archive.read("EPUB/toc.ncx"))
    if _text(ncx.find("{*}docTitle/{*}text")) != _saved(title):
        raise Mismatch("The NCX book title changed.")
    points = ncx.findall("{*}navMap//{*}navPoint")
    if len(points) != len(starts):
        raise Mismatch("The NCX chapter count changed.")
    for index, (point, (label, href)) in enumerate(zip(points, starts), 1):
        if (point.get("playOrder") != str(index)
                or _text(point.find("{*}navLabel/{*}text")) != label
                or point.find("{*}content").get("src") != href):
            raise Mismatch(f"The NCX entry changed at chapter {index}.")
    return nav


def _actual(root):
    # Compare each block independently so styles cannot move across paragraphs.
    handled = set()
    role = "{" + epub.EPUB + "}type"
    for element in root.find("{*}body").iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "img":
            yield "image", element.get("src", "")
            yield "description", _normalized(element.get("alt", ""))
        elif tag == "figcaption" and _text(element):
            yield "caption", (_text(element), inline_styles.rendered(element))
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            yield "heading", (_text(element), inline_styles.rendered(element))
        elif tag == "li" and element.get("class") == "toc-entry":
            title = element.find('.//{*}span[@class="toc-title"]')
            label = element.find('.//{*}span[@class="toc-page"]')
            links = element.findall(".//{*}a")
            handled.update(links)
            yield "contents", (_text(title), _text(label), [a.get("href") for a in links], inline_styles.rendered(element))
        elif tag == "li":
            yield "list-item", (_text(element), inline_styles.rendered(element))
        elif tag == "aside":
            links = element.findall(".//{*}a")
            handled.update(links)
            if links and (element.get(role) != "footnote" or any(
                not _text(a) or a.get("aria-label") != "Back to reference " + _text(a) for a in links
            )):
                raise Mismatch("The footnote return label changed.")
            yield "return", (element.get("id"), [a.get("href") for a in links])
        elif tag == "a" and element not in handled:
            yield "reference", (element.get("id"), element.get("href"), element.get(role), _text(element))
        elif tag == "p":
            value = _text(element)
            # Unnumbered notes receive a generated backlink. Numeric labels
            # are part of the saved text and must remain in the comparison.
            link = element.find('.//{*}a[@aria-label="Back to reference ↩"]')
            if link is not None and _text(link) == "↩":
                value = value.removeprefix("↩").lstrip()
            kind = "index-entry" if element.get("class") == "index-entry" else "text"
            yield kind, (value, inline_styles.rendered(element))


def _check_layout(package, fixed):
    metadata = package.find("{*}metadata")
    layout = "pre-paginated" if fixed else "reflowable"
    for key, value in (("rendition:layout", layout), ("rendition:spread", "none" if fixed else "auto")):
        declarations = metadata.findall(f'{{*}}meta[@property="{key}"]')
        implicit = not fixed and key == "rendition:spread" and not declarations
        if not implicit and (len(declarations) != 1 or _text(declarations[0]) != value
                             or "refines" in declarations[0].attrib):
            raise Mismatch("The book layout or spread setting changed.")
        # A local override can silently change just one half of a split page.
        for item in package.find("{*}spine"):
            for prop in item.get("properties", "").split():
                if prop.startswith(key + "-") and prop != f"{key}-{value}":
                    raise Mismatch("A reading section overrides the saved layout.")


def _image_size(archive, name):
    # Image.open inspects the header without decoding the illustration.
    with archive.open("EPUB/" + name) as member, Image.open(member) as image:
        return image.size


def _viewport_matches(root, size):
    viewports = root.findall('{*}head/{*}meta[@name="viewport"]')
    if len(viewports) != 1:
        return False
    fields = viewports[0].get("content", "").split(",")
    dimensions = sorted(tuple(part.strip() for part in field.split("=")) for field in fields)
    return dimensions == [("height", str(size[1])), ("width", str(size[0]))]


def verify(book, directory, archive_path):
    """Read one spine document at a time. Fail closed on lost, repeated or changed content."""
    checked = {}
    catalog = export_assets.ImageCatalog(book, directory)
    quality = book["settings"].get("export_quality", "balanced")
    try:
        with ZipFile(archive_path) as archive:
            package = ET.fromstring(archive.read("EPUB/package.opf"))
            _check_metadata(package, book)
            manifest = {el.attrib["id"]: el.attrib["href"] for el in package.find("{*}manifest")}
            order = [manifest[ref.attrib["idref"]] for ref in package.find("{*}spine")]
            if order and order[0] == "kepubify-titlepage-dummy.xhtml":
                order.pop(0)
            documents = list(_documents(book, directory))
            fixed = epub.page_edition(book["chapters"])
            _check_layout(package, fixed)
            language = book["metadata"].get("language", "en")
            targets = _page_targets(order, documents, fixed)
            nav = _check_navigation(archive, package, manifest, order, documents, book["metadata"]["title"])
            if not reading_positions.page_list_matches(nav, targets):
                raise Mismatch("Source page labels or destinations changed.")
            seen_pages = set()
            for pos, (name, expected) in enumerate(zip_longest(order, documents), 1):
                if name is None or expected is None:
                    raise Mismatch(f"The reading order changed at section {pos}.")
                root = ET.fromstring(archive.read("EPUB/" + name))
                titles = root.findall("{*}head/{*}title")
                if len(titles) != 1 or _text(titles[0]) != _saved(expected.title):
                    raise Mismatch(f"The document title changed in section {pos}.")
                if not reading_positions.markers_match(root, expected.blocks, expected.heading, fixed, seen_pages):
                    raise Mismatch(f"Source page markers differ in section {pos}.")
                if not block_semantics.matches(root, expected.blocks, expected.heading, fixed, language):
                    raise Mismatch(f"The block structure or reading direction changed in section {pos}.")
                items = _expected(expected.blocks, expected.heading, targets)
                for index, (wanted, actual) in enumerate(zip_longest(items, _actual(root)), 1):
                    if wanted == ("description", "") and actual and actual[0] == "description":
                        # A generated fallback is allowed when no description was supplied.
                        continue
                    if wanted and wanted[0] == "image":
                        original = wanted[1].removeprefix("images/")
                        wanted = ("image", "images/" + catalog.resolve(original))
                    if actual != wanted:
                        raise Mismatch(f"Content differs in section {pos} at item {index}.")
                    kind, value = actual
                    if kind != "image":
                        continue
                    if value not in checked:
                        asset = directory / "assets" / value.removeprefix("images/")
                        preset = export_assets.image_quality(book, asset.name, quality)
                        if not export_assets.matches(archive, asset, preset):
                            raise Mismatch(f"Illustration differs in section {pos} at item {index}.")
                        checked[value] = _image_size(archive, value) if fixed else None
                    if fixed and not _viewport_matches(root, checked[value]):
                        raise Mismatch(f"The viewport no longer fits the artwork in section {pos}.")
    except (BadZipFile, KeyError, OSError, ET.ParseError, AttributeError) as exc:
        raise Mismatch("Could not compare the saved book with the download.") from exc
    return {"blocks": sum(len(c["blocks"]) for c in book["chapters"]),
            "images": sum(b["type"] == "image" for c in book["chapters"] for b in c["blocks"])}
