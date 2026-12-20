"""Preview an isolated PDF range, then publish exactly the checked replacement."""
from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from PIL import Image

from backend import editions, spreads, worker
from backend.models import Block, BookUpdate
from backend.retry_boundaries import PROBE_RADIUS, compare_boundaries
from backend.storage import ROOT, atomic_json, book_dir, read_book, tool_path


def blocks(book):
    return [b for chapter in book["chapters"] for b in chapter["blocks"]]


def linked_ranges(all_blocks):
    """Include continuations and the full distance between a note and its reference."""
    by_id = {b["id"]: b["source_page"] for b in all_blocks}
    for b in all_blocks:
        start = b["source_page"]
        ends = [start, b.get("source_end_page", start)]
        ends.extend(by_id[r["note_id"]] for r in b.get("runs", []) if r.get("note_id") in by_id)
        if min(ends) != max(ends):
            yield min(ends), max(ends)


def affected(book, page, reconstructed=None):
    """Close the selection over joined paragraphs and paired note references."""
    lo = book["settings"]["start_page"]
    hi = book["settings"]["end_page"] or book["stats"]["total_pages"]
    if not lo <= page <= hi or not book.get("chapters"):
        raise ValueError("Choose a page in this edition.")
    all_blocks = blocks(book)
    if reconstructed is None and not book.get("source_spans") and lo != hi and any(b["type"] != "image" for b in all_blocks):
        raise ValueError("Check the PDF boundaries in this older edition before trying again.")
    spans = [*(reconstructed or []), *linked_ranges(all_blocks)]
    first = last = page
    while True:
        before = first, last
        for a, z in spans:
            if a <= last and z >= first:
                first, last = min(a, first), max(z, last)
        if before == (first, last):
            break
    if first < lo or last > hi or last - first >= 8:
        raise ValueError(f"Linked text spans pages {first}–{last}. Edit the chapter or rebuild it as a whole.")
    selected = list(range(first, last + 1))
    indexes = [i for i, ch in enumerate(book["chapters"]) if any(b["source_page"] in selected for b in ch["blocks"])]
    if len(indexes) != 1:
        raise ValueError(f"Pages {first}–{last} are empty or cross a chapter split. Edit the chapter to keep that structure.")
    chapter = book["chapters"][indexes[0]]
    body = [b for b in chapter["blocks"] if b["type"] != "footnote"]
    positions = [i for i, b in enumerate(body) if b["source_page"] in selected]
    if not positions or len(positions) != positions[-1] - positions[0] + 1:
        raise ValueError("The page has moved blocks. Edit the chapter to keep their order.")
    return selected, indexes[0]


def _extract(pdf, directory, request):
    from backend.extract import extract_document
    result = extract_document(pdf, str(directory / "assets"), request["settings"], known_metadata=request["metadata"])
    atomic_json(directory / "result.json", result)


def _read_range(book, stage, settings):
    subprocess.run([sys.executable, "-m", "backend.page_retry", str(book_dir(book["id"]) / "source.pdf"), str(stage)],
                   input=json.dumps({"settings": settings, "metadata": book["metadata"]}),
                   text=True, cwd=str(ROOT), check=True, timeout=300)
    result = json.loads((stage / "result.json").read_text())
    if "error" in result:
        raise ValueError(result["error"])
    return result


def _selection(book, page, stage):
    settings = book["settings"]
    lo = settings["start_page"]
    hi = settings["end_page"] or book["stats"]["total_pages"]
    if not lo <= page <= hi or not book.get("chapters"):
        raise ValueError("Choose a page in this edition.")
    if book.get("source_spans") or lo == hi or all(b["type"] == "image" for b in blocks(book)):
        return (*affected(book, page), False, [])

    # Old imports know where each paragraph starts but may lack its final
    # sheet. Probe only the largest possible retry group and its two edges.
    start, end = max(lo, page - PROBE_RADIUS), min(hi, page + PROBE_RADIUS)
    with tempfile.TemporaryDirectory(dir=stage) as scratch:
        replay = _read_range(book, Path(scratch), dict(settings, start_page=start, end_page=end, cover_page=None))
        joins, changed = compare_boundaries(blocks(book), blocks(replay), start, end)
    pages, index = affected(book, page, joins)
    uncertain = sorted(n for n in changed if pages[0] - 1 <= n <= pages[-1] + 1)
    return pages, index, True, uncertain


def _thumbnail(path):
    with Image.open(path) as img:
        img.thumbnail((840, 1000))
        output = io.BytesIO()
        img.convert("RGB").save(output, format="JPEG", quality=86)
        return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _preserve_links(book, pages, replacement, warnings):
    def key(b):
        return b["source_page"], b["text"], b.get("page_label")
    old = [b for b in blocks(book) if b["source_page"] in pages and b["type"] == "toc-entry"]
    new = [b for b in replacement if b["type"] == "toc-entry"]
    if not old and not new:
        return
    old_counts, new_counts = Counter(map(key, old)), Counter(map(key, new))
    targets = {key(b): b["target_page"] for b in old if b.get("target_page")}
    for b in new:
        k = key(b)
        if k in targets and old_counts[k] == new_counts[k] == 1:
            b["target_page"] = targets[k]
    warnings[:] = [w for w in warnings if w["code"] != "contents_unlinked"]
    destinations = {b["source_page"] for b in blocks(book)} | set(pages)
    unresolved = {b["source_page"] for b in new if b.get("target_page") not in destinations}
    if unresolved:
        warnings.append(dict(code="contents_unlinked", pages=sorted(unresolved), severity="warning",
                             message="Some contents entries have no confirmed destination in this edition."))


def preview(book, request):
    directory = book_dir(book["id"])
    # Only one outstanding proposal per book. Startup also collects abandoned work.
    for old in directory.glob(".edition-next-*"):
        if (old / "proposal.json").is_file():
            shutil.rmtree(old)
    stage = editions.stage(book)
    try:
        pages, index, reconstructed, uncertain = _selection(book, request.page, stage)
        if request.mode == "split":
            result = spreads.split(book, pages, directory, stage / "assets", request.split_percent)
        else:
            settings = dict(book["settings"], start_page=pages[0], end_page=pages[-1], cover_page=None,
                            mode="facsimile" if request.mode == "facsimile" else "reflow",
                            ocr="always" if request.mode == "ocr" else "off", ocr_language=request.ocr_language)
            result = _read_range(book, stage, settings)
        replacement = [Block(**b).model_dump(exclude_none=True) for b in blocks(result)]
        for b in replacement:
            if b["type"] != "footnote":
                b["id"] = "retry-" + uuid.uuid4().hex
        represented = {n for b in replacement for n in range(b["source_page"], b.get("source_end_page", b["source_page"]) + 1)}
        if set(pages) != represented:
            raise ValueError("This would omit a page. Try preserving the page image instead.")
        notes = [w for w in result["warnings"] if w["pages"]]
        if request.mode == "facsimile":
            notes.append({"code": "preserved_pages", "pages": pages, "severity": "info",
                          "message": "These pages keep their PDF layout as images. Text cannot resize."})
        _preserve_links(book, pages, replacement, notes)
        proposal = dict(updated_at=book["updated_at"], pages=pages, chapter=index,
                        reconstructed=reconstructed, uncertain_pages=uncertain,
                        replacement=replacement, warnings=notes)
        atomic_json(stage / "proposal.json", proposal)
        images = {b["src"]: _thumbnail(stage / "assets" / b["src"]) for b in replacement if b.get("src")}
        return dict(proposal, token=stage.name.split("-")[-1], images=images)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _merge(book, proposal):
    pages = proposal["pages"]
    chapter = book["chapters"][proposal["chapter"]]
    new = proposal["replacement"]
    items = chapter["blocks"]
    at = next(i for i, b in enumerate(items) if b["source_page"] in pages and b["type"] != "footnote")
    def kept(rows):
        return [b for b in rows if b["source_page"] not in pages]

    body = [b for b in new if b["type"] != "footnote"]
    notes = [b for b in new if b["type"] == "footnote"]
    after = kept(items[at:])
    # New notes stay at chapter end, in source order among existing endnotes.
    end = next((i for i, b in enumerate(after) if b["type"] == "footnote" and b["source_page"] > pages[-1]), len(after))
    chapter["blocks"] = kept(items[:at]) + body + after[:end] + notes + after[end:]
    BookUpdate(chapters=book["chapters"])
    all_blocks = blocks(book)
    preserved = {b["source_page"] for b in all_blocks if spreads.is_sheet(b)}
    warnings = {}
    for w in book["warnings"]:
        if w["code"] == "facsimile" and len(preserved) != book["stats"]["pages"]:
            continue
        remaining = [p for p in w["pages"] if p not in pages]
        if remaining or not w["pages"]:
            warnings[w["code"]] = dict(w, pages=remaining)
    for w in proposal["warnings"]:
        item = warnings.setdefault(w["code"], w)
        item["pages"] = sorted(set(item["pages"]) | set(w["pages"]))
    book["warnings"] = list(warnings.values())
    # A local replay cannot certify boundaries elsewhere in a legacy book.
    if not proposal.get("reconstructed"):
        book["source_spans"] = True
    book["stats"].update(images=sum(b["type"] == "image" for b in all_blocks),
                         words=sum(len(b["text"].split()) for b in all_blocks),
                         ocr_pages=len(warnings.get("ocr_review", {}).get("pages", [])),
                         preserved_pages=len(preserved))
    return book


def publish_replacements(book, stage, proposals):
    """Merge the selected groups into one validated edition with a single undo."""
    candidate = read_book(book["id"])
    pages = set()
    for proposal in proposals:
        candidate = _merge(candidate, proposal)
        pages.update(proposal["pages"])
    outside = {b.get("src") for b in blocks(book) if b["source_page"] not in pages}
    assets = stage / "assets"
    # No live file is opened for writing, including the current custom cover.
    for src in (book_dir(book["id"]) / "assets").iterdir():
        if (assets / src.name).exists():
            if src.name in outside:
                raise ValueError("Another page shares this image. Keep the current version.")
        elif src.is_file():
            shutil.copy2(src, assets / src.name)
    worker.prepare_exports(candidate, stage, "both" if tool_path("kepubify") else "epub")
    return editions.publish(book, candidate, stage)


def finish(book, token, apply, confirm_boundaries=False):
    if not re.fullmatch("[0-9a-f]{32}", token):
        raise ValueError("Preview the page again.")
    directory = book_dir(book["id"])
    stage = directory / (".edition-next-" + token)
    path = stage / "proposal.json"
    if not path.is_file():
        raise ValueError("The preview expired. Preview the page again.")
    try:
        if not apply:
            return
        proposal = json.loads(path.read_text())
        if proposal["updated_at"] != book["updated_at"]:
            raise ValueError("This book has changed. Reopen it and preview the page again.")
        if proposal.get("uncertain_pages") and not confirm_boundaries:
            raise ValueError("Compare the saved paragraphs with the PDF and confirm the page boundaries first.")
        return publish_replacements(book, stage, [proposal])
    finally:
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    try:
        _extract(sys.argv[1], Path(sys.argv[2]), json.load(sys.stdin))
    except ValueError as exc:
        atomic_json(Path(sys.argv[2]) / "result.json", {"error": str(exc)})
