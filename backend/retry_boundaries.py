"""Read-only boundary evidence for editions saved before source_end_page."""
from collections import defaultdict

# A group may span at most eight PDF sheets. Check one sheet beyond each
# possible end as well, so a longer continuation is refused by affected().
PROBE_RADIUS = 8


def compare_boundaries(saved, replay, first, last):
    """Use source joins to expand a proposal without rewriting saved rows.

    A short replay can differ from a full import because the available margin
    and OCR evidence differs. Treat such differences exactly like a manual
    correction. Never choose the replay's words over the saved ones.
    """
    def signatures(blocks):
        rows = defaultdict(list)
        for block in blocks:
            page = block["source_page"]
            if first <= page <= last:
                rows[page].append((block["type"], block.get("text"), block.get("src")))
        return rows

    old, new = signatures(saved), signatures(replay)
    changed = {n for n in range(first, last + 1) if old[n] != new[n]}
    joins = []
    for block in replay:
        start = block["source_page"]
        end = block.get("source_end_page", start)
        if end > start:
            joins.append((start, end))
    return joins, changed
