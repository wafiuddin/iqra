# Locate changed blocks in Preview changes

Choose **Conversion → Preview changes** and compare up to eight pages. **Saved edition** and **New version** each show a count beside their heading. A sentence split into two paragraphs can give one change on the left and two on the right.

Use the up and down arrows beside a count to visit the previous or next difference on that side. With a keyboard, Tab to an arrow and press Enter or Space again to keep going. The outline marks the current passage. The count shows your position and wraps at the end. The PDF and the other pane keep their places.

**Show only passages to review** hides unchanged context. Turning it on or off restarts the passage counters. Neither filtering nor moving between differences selects anything. Use the checkbox below the comparison to choose a replacement. If a paragraph split or moved, review the whole group. [Keep saved paragraph](KEEP_PARAGRAPHS.md) is available only on pages where every paragraph still lines up safely.

## How Iqra marks passages

Each changed group from [Preview changes](PREVIEW_CHANGES.md) includes two lists. `changes.saved` points into that group's saved blocks. `changes.replacement` points into its proposed blocks. Positions start at zero and restart with each group, including groups that span several PDF pages.

| Saved blocks | Proposed blocks | Saved positions | Proposed positions |
| --- | --- | --- | --- |
| A B C D | A X C Y | 1, 3 | 1, 3 |
| A B C | A X B C | None | 1 |
| A B C | A C | 1 | None |
| A B C D | A X C Y D | 1 | 1, 3 |
| A B C D E F | A X Y C Z E F | 1, 3 | 1, 2, 4 |
| A B C D E F | A C B X D E Y F | 1, 2 | 1, 2, 3, 6 |
| A B | A A B A | 1 | 1, 2, 3 |

With equal counts, Iqra compares each position. If the counts differ, Iqra first matches the shared beginning and end. Inside the remaining range it looks for passages whose text and image path occur exactly once on each side. It skips a passage only when the complete blocks match and no other shared passage has moved across it.

The split in the fifth example leaves C in order. In the sixth, B and C trade places so both remain visible. In the last example only the first A is safely paired. Iqra keeps B in the review because a copy of A also appears after it.

The comparison includes literal text, block type, source span, heading level, contents destinations, formatting runs, note references, footnote IDs and the bytes of saved illustrations. Generated body IDs can change on every extraction and are ignored. The scan is linear in the number of blocks plus the content inspected.

## API and verification

`POST /api/books/{id}/preview-changes` can return a group with `"changes": {"saved": [1], "replacement": []}` when the proposal removes the second saved block. Neither list is a command. The server omits these hints from the staged proposal and rejects a `changes` field on apply. Existing group choices, boundary confirmation, discard and undo still apply.

Run `.venv/bin/python -m pytest -q tests/test_change_ranges.py tests/test_preview_changes.py tests/test_keep_paragraphs.py`. The six-page fixture covers a corrected paragraph, a sentence crossing a page turn, a swap and an inserted paragraph. Tests check all four groups, saved bytes after discard, and the staging record. A repeated-text case bounds the comparison count for 10,000 paragraphs. An image case uses distinct bytes with identical file sizes and timestamps. A bilingual quotation tests Arabic marks and emphasis.

In a [separate test library](AI_CONTEXT.md#browser-tests-in-a-separate-library), run [the browser checks](../tests/browser/preview-changes.spec.cjs). The 320 px case splits one paragraph and swaps two others. It checks focus, scrolling, page selection, both downloads and restoration of the original files.
