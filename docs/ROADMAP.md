# Iqra roadmap · Iteration 10

[Previous plan](ROADMAP-09.md) · [Results and decision log](ITERATIONS.md#iteration-9)

## 1. Preview improvements on an existing book

Earlier imports only benefit from extraction fixes after a retry or rebuild. A rebuild can replace chapter edits. Add an optional **Preview changes** action that runs locally on a temporary copy. Start with the affected chapter or a selected page range and include adjoining pages only where a paragraph or linked note crosses the boundary.

Show changed passages, reading order, page images and links beside the saved edition. Leave the current edition, undo point and downloads untouched on preview, cancellation or failure. If source ranges or edits conflict, keep the saved text and ask for a choice on that passage. Avoid word-count-only comparisons. The [newspaper test](COLUMNS.md) had every word and still read incorrectly.

**Acceptance** — On the [100-page book](LONG_BOOKS.md), keep a custom cover, manual corrections, note returns and unrelated reviews through preview, applying one accepted change and undo. Confirm both downloads and reading position. Test an interrupted job and a changed draft at 360 pixels. Record elapsed time and peak disk use.

## 2. Reflow two sections separated by a wide heading

Start with the three newspaper layouts that still need a whole-page image. Establish a divider only when whitespace separates the heading and each region independently supports two columns. Read the upper pair before the heading and then the lower pair. Preserve a sheet if a sidebar, image, table, direction change or line crossing the gap makes the order uncertain.

**Acceptance** — Compare paragraph sequence and italic spans in the PDF, saved blocks, paginated preview and both archives. Check Find at each transition. Include asymmetric widths, shuffled drawing order and a short heading on just one side. Keep all ten existing geometry checks and add at least one independently drawn page with changed margins between sections.

## 3. Bring repeated OCR uncertainties together

Start with the [remaining recognition errors](OCR_REVIEW.md#arabic-controls). In the Arabic trial, 19 of 30 missing final hamzas received no suggestion. Five Indonesian words still showed a lowercase l in place of capital I. Compare additional local readings against new print samples before offering a change. Let a reader visit similar occurrences one at a time from **Check OCR lines** using the existing draft search.

**Acceptance** — Report recovered errors and incorrect suggestions separately by language and font. Keep the 76 correct Arabic agreements free of new false suggestions and retain all 125 paragraph boundaries in the five-language set. Guard Jawi letters, names, dates and numbers. Require an explicit choice for each edit. Measure review time separately from recognition time.

## 4. Verify the edition

[Compare the new sample kit with cycle 9](VALIDATION.md#compare-two-releases) and explain every altered screen and destination. Check EPUB and KEPUB independently on a physical reader when available, then repeat the supported checks on a different screen size. Record firmware, format, first affected page and any unsupported actions in the 76-row checklist for each reader. Turn reproducible issues into original regression fixtures. Use the results to choose the next roadmap.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
