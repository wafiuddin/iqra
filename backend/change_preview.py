"""Check one range against fresh extraction without replacing any saved blocks."""
from __future__ import annotations

import filecmp
import json
import re
import shutil
import tempfile
import time
import uuid
from collections import Counter
from pathlib import Path

from pydantic import Field, StrictBool, StrictInt, model_validator

from backend import editions, page_retry, paragraph_keep
from backend.models import Block, StrictModel
from backend.retry_boundaries import PROBE_RADIUS, compare_boundaries
from backend.storage import atomic_json, book_dir


LIFETIME = 15 * 60
MARKER = "changes.json"
EXPIRED = "This comparison expired. Preview the changes again."
STALE = "This book has changed. Reopen it and preview the changes again."


class Preview(StrictModel):
    updated_at: str = Field(min_length=1, max_length=64)
    start_page: StrictInt = Field(ge=1, le=1500)
    end_page: StrictInt = Field(ge=1, le=1500)

    @model_validator(mode="after")
    def range_size(self):
        if not 0 <= self.end_page - self.start_page < 8:
            raise ValueError("Choose one to eight consecutive pages.")
        return self


class Choices(StrictModel):
    selected: list[StrictInt] = Field(min_length=1, max_length=8)
    confirm_boundaries: StrictBool = False
    keep: list[paragraph_keep.Keep] = Field(default_factory=list, max_length=8)


def _same(before, after, original, proposed):
    """Generated IDs are incidental. Text order, styling, references and pixels matter."""
    if before["type"] != "footnote":
        before, after = dict(before, id=""), dict(after, id="")
    if before != after:
        return False
    src = after.get("src")
    return not src or filecmp.cmp(original / src, proposed / src, shallow=False)


def _stable_middle(saved, fresh, start, end, original, proposed):
    """Yield exact, unique pairs that no other shared passage crosses."""
    def key(block):
        # A lookup hint only. Styling, links, source spans and pixels still
        # need to agree before we can leave a passage out of the review.
        return block.get("text"), block.get("src")

    counts = Counter(map(key, saved))
    first, last = {}, {}
    for j, block in enumerate(fresh):
        value = key(block)
        first.setdefault(value, j)
        last[value] = j

    # In a swap neither side can serve as an anchor. Bound the destination
    # by every later and earlier match, including all copies of repeated text.
    later = [len(fresh)] * len(saved)
    for i in range(len(saved) - 2, -1, -1):
        later[i] = min(later[i + 1], first.get(key(saved[i + 1]), len(fresh)))
    earlier = -1
    for i in range(end):
        value = key(saved[i])
        if value not in first:
            continue
        j = first[value]
        if (i >= start and counts[value] == 1 and j == last[value] and earlier < j < later[i]
                and _same(saved[i], fresh[j], original, proposed)):
            yield i, j
        earlier = max(earlier, last[value])


def _changes(saved, fresh, original, proposed):
    """Locate review positions within one group without guessing paragraph matches."""
    def same(index):
        return _same(saved[index], fresh[index], original, proposed)

    if len(saved) == len(fresh):
        indices = [i for i in range(len(saved)) if not same(i)]
        return {"saved": indices, "replacement": indices.copy()}

    # A split or join shifts the rest of the group. Trim the unchanged ends
    # first, stopping before either side of a repeated passage is used twice.
    limit = min(len(saved), len(fresh))
    start = tail = 0
    while start < limit and same(start):
        start += 1
    while start + tail < limit and same(-1 - tail):
        tail += 1
    left, right = len(saved) - tail, len(fresh) - tail
    matched_saved, matched_fresh = set(), set()
    if start < min(left, right):
        for i, j in _stable_middle(saved, fresh, start, left, original, proposed):
            matched_saved.add(i)
            matched_fresh.add(j)
    return {"saved": [i for i in range(start, left) if i not in matched_saved],
            "replacement": [j for j in range(start, right) if j not in matched_fresh]}


def _proposal(book, pages, chapter, old, fresh, warnings, uncertain, source, proposed):
    saved = [b for b in old if b["source_page"] in pages]
    replacement = [Block(**b).model_dump(exclude_none=True) for b in fresh if b["source_page"] in pages]
    coverage = {n for b in replacement for n in range(b["source_page"], b.get("source_end_page", b["source_page"]) + 1)}
    if coverage != set(pages) or not any(b["type"] != "footnote" for b in replacement):
        raise ValueError("The new reading does not account for every page. Keep the saved text.")
    notices = [dict(w, pages=sorted(set(w["pages"]).intersection(pages))) for w in warnings
               if set(w["pages"]).intersection(pages)]
    page_retry._preserve_links(book, pages, replacement, notices)
    changes = _changes(saved, replacement, source, proposed)
    if not any(changes.values()):
        return None
    for b in replacement:
        if b["type"] != "footnote":
            b["id"] = "change-" + uuid.uuid4().hex
    return dict(pages=pages, chapter=chapter, saved=saved, replacement=replacement, changes=changes, warnings=notices,
                reconstructed=not book.get("source_spans"),
                uncertain_pages=sorted(n for n in uncertain if pages[0] - 1 <= n <= pages[-1] + 1))


def _groups(book, request, scratch):
    settings = book["settings"]
    lo = settings["start_page"]
    hi = settings["end_page"] or book["stats"]["total_pages"]
    # One bounded read provides context on both sides for margin detection,
    # cross-page joins and continued notes. Context alone is never proposed.
    first = max(lo, request.start_page - PROBE_RADIUS)
    last = min(hi, request.end_page + PROBE_RADIUS)
    result = page_retry._read_range(book, scratch, dict(settings, start_page=first, end_page=last, cover_page=None))
    old, fresh = page_retry.blocks(book), page_retry.blocks(result)
    spans = list(page_retry.linked_ranges(fresh))
    uncertain = set()
    if not book.get("source_spans"):
        _, uncertain = compare_boundaries(old, fresh, first, last)
    source = book_dir(book["id"]) / "assets"
    todo = set(range(request.start_page, request.end_page + 1))
    groups, unchanged, skipped = [], [], []
    while todo:
        page = min(todo)
        pages = [page]
        try:
            pages, chapter = page_retry.affected(book, page, spans)
            group = _proposal(book, pages, chapter, old, fresh, result["warnings"],
                              uncertain, source, scratch / "assets")
        except ValueError as exc:
            skipped.append(dict(pages=pages, reason=str(exc)))
        else:
            if group:
                groups.append(group)
            else:
                unchanged.extend(pages)
        todo.difference_update(pages)
    return dict(groups=groups, unchanged=unchanged, skipped=skipped)


def preview(book, request):
    if request.updated_at != book["updated_at"]:
        raise ValueError(STALE)
    settings = book["settings"]
    if not (book.get("chapters") and settings["start_page"] <= request.start_page
            and request.end_page <= (settings["end_page"] or book["stats"]["total_pages"])):
        raise ValueError("Choose a range in this edition.")
    directory = book_dir(book["id"])
    for path in directory.glob(".edition-next-*/" + MARKER):
        shutil.rmtree(path.parent, ignore_errors=True)
    stage = editions.stage(book)
    keep = False
    try:
        with tempfile.TemporaryDirectory(dir=stage) as tmp:
            scratch = Path(tmp)
            response = _groups(book, request, scratch)
            groups = response["groups"]
            response.update(token="", updated_at=book["updated_at"])
            if not groups:
                return response
            # Only new images belonging to changed groups survive the preview.
            # The saved block text and thumbnails need not be stored twice.
            pending = stage / "pending"
            pending.mkdir()
            proposals = []
            for group in groups:
                proposals.append({key: value for key, value in group.items() if key not in {"saved", "changes"}})
                group["keepable"] = paragraph_keep.eligible(book, group, group["saved"])
                group["images"] = {}
                for src in {b["src"] for b in group["replacement"] if b.get("src")}:
                    (scratch / "assets" / src).rename(pending / src)
                    group["images"][src] = page_retry._thumbnail(pending / src)
        atomic_json(stage / MARKER, dict(updated_at=book["updated_at"], created=time.monotonic(), groups=proposals))
        response["token"] = stage.name.split("-")[-1]
        keep = True
        return response
    finally:
        if not keep:
            shutil.rmtree(stage, ignore_errors=True)


def _claim(directory, token):
    """Only the winner of the rename can use or discard these exact staged files."""
    if not re.fullmatch("[0-9a-f]{32}", token):
        raise ValueError(EXPIRED)
    path = directory / (".edition-next-" + token)
    if not (path / MARKER).is_file():
        raise ValueError(EXPIRED)
    try:
        return path.rename(directory / (".edition-next-" + uuid.uuid4().hex))
    except FileNotFoundError:
        raise ValueError(EXPIRED)


def expire(directory, token):
    try:
        stage = _claim(directory, token)
    except ValueError:  # Cancelled, applied, superseded or removed.
        return
    shutil.rmtree(stage, ignore_errors=True)


def finish(book, token, choices=None):
    stage = _claim(book_dir(book["id"]), token)
    try:
        if choices is None:
            return
        proposal = json.loads((stage / MARKER).read_text())
        if time.monotonic() - proposal["created"] >= LIFETIME:
            raise ValueError(EXPIRED)
        if book["updated_at"] != proposal["updated_at"]:
            raise ValueError(STALE)
        selected = [group for group in proposal["groups"] if group["pages"][0] in choices.selected]
        if len(selected) != len(choices.selected):
            raise ValueError("Select each changed group only once, using its first page.")
        if any(group["uncertain_pages"] for group in selected) and not choices.confirm_boundaries:
            raise ValueError("Compare and confirm the uncertain page boundaries before applying.")
        if choices.keep:
            paragraph_keep.retain(book, selected, choices.keep)
        assets = stage / "assets"
        assets.mkdir()
        for src in {b["src"] for group in selected for b in group["replacement"] if b.get("src")}:
            (stage / "pending" / src).rename(assets / src)
        return page_retry.publish_replacements(book, stage, selected)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
