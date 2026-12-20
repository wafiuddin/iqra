# Locate changed blocks in Preview changes

Each changed group from [Preview changes](PREVIEW_CHANGES.md) includes two lists. `changes.saved` points into that group's saved blocks. `changes.replacement` points into its proposed blocks. Positions start at zero and restart with each group, including groups that span several PDF pages.

| Saved blocks | Proposed blocks | Saved positions | Proposed positions |
| --- | --- | --- | --- |
| A B C D | A X C Y | 1, 3 | 1, 3 |
| A B C | A X B C | None | 1 |
| A B C | A C | 1 | None |
| A B C D | A X C Y D | 1, 2 | 1, 2, 3 |

With equal counts, Iqra compares each position. If the counts differ, it removes the shared beginning and end from consideration and flags everything between them. The last example includes C on both sides because its neighbors changed. Repeated lines match from the beginning first. These positions identify what to check. They cannot establish which copy of a repeated passage the author intended to move.

The comparison includes literal text, block type, source span, heading level, contents destinations, formatting runs, note references, footnote IDs and the bytes of saved illustrations. Generated body IDs can change on every extraction and are ignored. The scan is linear in the number of blocks plus the content inspected.

## API and verification

`POST /api/books/{id}/preview-changes` can return a group with `"changes": {"saved": [1], "replacement": []}` when the proposal removes the second saved block. Neither list is a command. The server omits these hints from the staged proposal and rejects a `changes` field on apply. Existing group choices, boundary confirmation, discard and undo still apply.

Run `.venv/bin/python -m pytest -q tests/test_change_ranges.py tests/test_preview_changes.py`. The six-page fixture covers a corrected paragraph, a sentence crossing a page turn, a swap and an inserted paragraph. Tests check all four groups, saved bytes after discard, and the staging record. A repeated-text case bounds the comparison count for 10,000 paragraphs. An image case uses distinct bytes with identical file sizes and timestamps.
