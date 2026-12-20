# Checking a download against the saved book

New exports receive two separate checks. EPUBCheck or the built-in structural checks look for format errors. Iqra then reads the completed archive in spine order and compares it with the saved chapters. This runs locally during export, including retries, rebuilds and restoring backups.

## What the counts mean

A block is one saved heading, paragraph, quotation, list item, printed contents or index entry, note or image. An image with a caption counts as one image block. Repeated illustrations count each time they occur. Generated headings, an independent cover and the KEPUB layout page add no saved blocks. A source sheet used once as an opening cover still counts. Separate spread halves count individually.

The comparison checks text and block order, printed labels, punctuation, accents, image references, supplied descriptions, captions and image bytes. It reads one spine document at a time and compares distinct image files in 256 KiB chunks. It allows layout whitespace changes, KEPUB position spans and generated return symbols. Missing or extra paragraphs still fail.

A match verifies the saved reading content in that file. It cannot identify an OCR error already in the saved text, judge the original reading order, verify each style or predict a device's pagination. Compare scans against the PDF. Follow key links in [File preview](FILE_PREVIEW.md).

## When a check fails

The affected format stays unavailable. If KEPUB alone failed during a direct export, you can still download the checked EPUB. A failed staged replacement keeps the previous edition. Inspect the validation report. Section numbers count spine documents, including a separate cover. Item positions refer to the ordered text and image checks inside that section.

Older editions have no content counts. Generate the files again from the saved book for the new check. Iqra does not alter earlier downloads on disk.

## Regression evidence

The [mutation tests](../tests/test_fidelity.py) include punctuation, a reordered spine, a missing chapter, repeated or exchanged paragraphs, an omitted image occurrence, replaced PNG bytes, a missing description, a changed caption and a changed printed label. All 11 changed files passed structural checks. The new comparison rejected all 11. Separate [publication tests](../tests/test_export_checks.py) check that an unconfirmed file is never advertised, including in progress updates.

The [browser scenarios](../tests/browser/export-check.spec.cjs) cover old results, a failed pair, stale drafts and a 320 px dialog. The [studio check](../tests/browser/studio.spec.cjs) edits a real PDF and compares both displayed counts with the newly saved chapters before downloading the files.
