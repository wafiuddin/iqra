"""Compare the places where saved emphasis applies, independent of KEPUB span boundaries."""

STYLES = {"em": "italic", "strong": "bold", "sup": "superscript"}


def _ranges(parts):
    # Text is checked separately, including word boundaries. Ignore layout
    # whitespace here so an extra position span cannot move emphasis.
    ranges = []
    offset = 0
    for text, active in parts:
        width = len("".join(text.split()))
        if not width:
            continue
        if active:
            start = offset
            if ranges and ranges[-1][1:] == (offset, active):
                start = ranges.pop()[0]
            ranges.append((start, offset + width, active))
        offset += width
    return ranges


def saved(block, clean):
    # Editing the text can leave obsolete runs. The writer discards those.
    runs = block.get("runs")
    if not runs or "".join(run["text"] for run in runs) != block.get("text", ""):
        return []
    return _ranges((clean(run["text"]), frozenset(key for key in STYLES.values() if run.get(key)))
                   for run in runs)


def _parts(node, active=frozenset()):
    # The exporter adds this return arrow before notes without a leading
    # number. Numeric backlinks still belong to the original text.
    if node.get("aria-label") == "Back to reference ↩":
        return
    style = STYLES.get(node.tag.rsplit("}", 1)[-1])
    if style:
        active = active.union((style,))
    if node.text:
        yield node.text, active
    for child in node:
        yield from _parts(child, active)
        if child.tail:
            yield child.tail, active


def rendered(node):
    return _ranges(_parts(node)) if len(node) else []
