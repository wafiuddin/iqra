"""Check saved block roles and reading directions independently of displayed text."""
from itertools import chain, zip_longest

from . import epub
from .reading_positions import OWNERS, ROLE

_CONTAINERS = {"blockquote": "quote", "aside": "footnote", "ul": "list-item", "ol": "toc-entry"}


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def _owners(parent, direction, container=None):
    """Skip KEPUB wrappers while retaining their inherited text direction."""
    direction = parent.get("dir", direction)
    if _tag(parent) in _CONTAINERS:
        container = parent
    for node in parent:
        if _tag(node) in OWNERS:
            yield node, node.get("dir", direction), container
        else:
            yield from _owners(node, direction, container)


def _role_matches(block, node, container):
    kind = block["type"]
    if container is not None:
        actual = _CONTAINERS[_tag(container)]
        if actual == "footnote":
            # An unlinked note keeps its class but has no EPUB role.
            if "footnote" not in container.get("class", "").split() or container.get(ROLE, "footnote") != "footnote":
                return False
        return actual == kind
    if kind == "heading":
        level = max(1, min(6, block.get("level") or 2))
        return _tag(node) == f"h{level}"
    return kind not in _CONTAINERS.values()


def _direction_matches(block, node, direction, base):
    kind = block["type"]
    text = block.get("text", "")
    expected = epub.text_direction(text, base)
    if kind == "image":
        caption = node.find("{*}figcaption")
        return not text or (caption is not None and caption.get("dir", direction) == expected)
    if kind not in ("toc-entry", "index-entry"):
        return direction == expected

    # The row preserves RTL hierarchy even when its title starts in Latin.
    if direction != ("rtl" if base == "rtl" else expected):
        return False
    if kind == "index-entry":
        if base == "ltr":
            return True
        inner = next((child for child in node if child.get(ROLE) != "pagebreak"), None)
        return inner is not None and inner.get("dir", direction) == expected

    title = node.find('.//{*}span[@class="toc-title"]')
    if title is None or title.get("dir", direction) != expected:
        return False
    if block.get("page_label"):
        label = node.find('.//{*}span[@class="toc-page"]')
        return label is not None and label.get("dir", direction) == epub.text_direction(block["page_label"], direction)
    return True


def matches(root, blocks, heading, fixed, language):
    base = "rtl" if epub.is_rtl_language(language) else "ltr"
    if (root.get("lang") != language or root.get("{http://www.w3.org/XML/1998/namespace}lang") != language
            or root.get("dir", "ltr") != base):
        return False
    if fixed or (blocks and not blocks[0].get("source_page")):
        return True  # Full sheets and the separate cover have no reading paragraphs.
    if heading is not None:
        blocks = chain([dict(type="heading", level=1, text=heading)], blocks)
    for block, owner in zip_longest(blocks, _owners(root.find("{*}body"), base)):
        if block is None or owner is None:
            return False
        node, direction, container = owner
        if not _role_matches(block, node, container) or not _direction_matches(block, node, direction, base):
            return False
    return True
