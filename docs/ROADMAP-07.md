# Iqra roadmap · Iteration 7

[Previous plan](ROADMAP-06.md) · [Results and decision log](ITERATIONS.md#iteration-6)

## 1. Find a passage without uploading it

Search across all draft chapters, including captions, lists, notes, indexes and printed contents. Keep the query in memory. Offer snippets with chapter and PDF page. Match case-insensitively, ignore optional Arabic vowel marks and tatweel in a search copy and keep distinct Jawi letters. Handle repeated results, long books and cancellation with bounded batches.

## 2. Jump to the exact occurrence

Move the reader to the selected text offset across styled runs, even with two chapters on one PDF page. Preserve the position through type changes and reload. In the editor, select the exact text for a manual correction. Keep edits and downloads unchanged on search or cancellation. Verify keyboard use, narrow layout, right-to-left results, notes, repeated text and draft-only edits.

## Next decision

One new comparison found a page that looked upright in the PDF but read in reverse paragraph order. Reproduce the interaction between content orientation, crop boxes and PDF rotation settings.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
