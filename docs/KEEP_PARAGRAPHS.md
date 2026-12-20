# Keep a correction while applying other changes

In **Conversion → Preview changes**, compare the saved page with its proposed replacement. Select a page to reveal **Keep saved paragraph** beside eligible passages. Tick the saved corrections you want to retain, review the remaining changes and apply the selection. To keep everything on a page, leave that page unselected.

Iqra keeps the entire chosen paragraph, including its spelling, emphasis and original block ID. Other paragraphs on a selected page come from the reviewed proposal. A single **Undo rebuild** restores the previous edition and downloads.

## When the option appears

- The group covers one page with known source boundaries. The saved page and proposal have the same number of independent paragraphs, with at least two changes.
- Neither side has a warning on this page. OCR reminders on unrelated pages can remain. Missing OCR page locations, reconstructed boundaries and uncertain joins prevent partial replacement.
- The page contains 2–32 plain paragraphs of 20–1,000 characters each. Styles can stay when the runs reproduce the text and contain no note links. Images, headings, notes, contents links and cross-page text need whole-group review.
- Corresponding paragraphs differ by at most 10% of the longer text, capped at eight character insertions, removals or substitutions. Style-only differences can qualify.
- To avoid matching the wrong occurrence, Iqra compares three-character fragments across different paragraph positions on both sides. It ignores case, punctuation and digits for this check. Fewer than ten distinct fragments or at least 70% overlap with the smaller set rules out partial replacement.
- A paragraph that also passes the edit test at another position rules out partial replacement. For repetitive pages, Iqra stops offering individual choices when extra comparisons would exceed a budget of 64,000 characters.

These checks deliberately leave uncertain pages for [whole-group review](PREVIEW_CHANGES.md). Similarity cannot establish whether a spelling is correct. Compare the passage with the PDF before choosing it.

## API and regression checks

A preview group exposes `keepable` as [zero-based positions](CHANGED_BLOCKS.md) in its saved blocks. An empty list leaves only the whole-group choice. The interface displays paragraph numbers starting at one.

This example applies page two while keeping its first saved paragraph.

```json
{"selected":[2],"keep":[{"page":2,"indices":[0]}]}
```

Omit `keep` to apply the whole selection. The server rechecks each request against the current saved version and its single-use staged proposal. It accepts positions only. It rejects duplicate choices, unselected pages, unchanged positions, keeping every change, stale versions and client-supplied text.

Run `.venv/bin/python -m pytest -q tests/test_keep_paragraphs.py tests/test_change_ranges.py tests/test_preview_changes.py`. The four-page fixture retains one styled correction and accepts another paragraph from the source. It checks both downloads, the original PDF, unrelated pages and restoration of the exact previous downloads.
