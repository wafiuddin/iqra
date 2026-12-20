# Iqra development log

## Iteration 1 · First edition and safe corrections

The [starting roadmap](ROADMAP-01.md) calls for device evidence, OCR disagreements, older books, an export preview, complex layouts and library tools. Keep each change local and independently reversible. Use the outcomes to choose the next three iterations, then publish a fresh plan.

### Device kit and capacity baseline

Prepared the eight built-in examples and the linked-note fixture as PDF, EPUB and KEPUB. The eight-book suite produced 304 matching grayscale screen pairs at eight sizes and no extra or missing paragraph breaks. Nine pairs of downloads passed EPUBCheck. The kit now includes 76 untested hardware checks. No physical reader was available. Presets used for software checks are test sizes only.

Run `.venv/bin/python scripts/measure_library.py` from the repository root on macOS or Linux. The script uses a new temporary library, 24 lines of generated English per page, 150 dpi image scans, English OCR and checked downloads. It samples the resident sizes of the app and concurrent descendants approximately every 150 ms. Shared memory can be counted more than once and a short peak can be missed. Saved sizes include the original and current project files. Existing projects and upload limits are unchanged.

| Case | Elapsed | Peak sampled RSS | Saved |
| --- | ---: | ---: | ---: |
| 100 text pages | 7.2 s | 570.1 MiB | 12.61 MiB |
| 12 scanned pages | 14.8 s | 835.7 MiB | 5.37 MiB |
| Queue with 3 text, 12 scanned and 100 text pages | 25.4 s | 821.8 MiB | 18.36 MiB |

These are single local runs. The scan recognized all twelve sheets. The queue completed in sequence. Human review time was not measured.

### Inspect a saved export

**File preview** renders the selected EPUB or KEPUB in a separate MuPDF process. The two software sizes are 360 × 740 and 758 × 1024. A wide screen initially opened the sheet after the requested manga image. Fixed-layout pages now use the spine document itself. Both formats passed the English, Arabic and manga checks with larger type. Chrome at 360 px retained the reader position and disabled the preview for an unsaved edit. An older ebook with hidden page anchors can open at the start of the matching chapter.

### Adjustable spreads

The default book keeps every sheet whole. The optional divider can move from 1% to 99% of the preserved width. Five cuts on a 1,001 pixel sheet reconstructed every pixel. Browser tests passed at 38% in left-to-right order and 61% in right-to-left order, including undo and restoring the selected side.

### Reading and library checks

- [Older books](LONG_BOOKS.md) retained 99 unrelated review decisions after a one-page retry in a 100-page example. Undo restored all 100. A separate backend test preserved an adjacent edit, italic style and linked note.
- [OCR review](OCR_REVIEW.md) matched 20 of 20 lines on five new sheets. Three wrong characters remained in 757. The skewed Jawi paragraph now stays separate. Keep human review available even on matching lines.
- [Mixed tables](TABLES.md) retained 20 surrounding lines, nine cells and a caption. The cropped grid matched the PDF raster exactly. Eight uncertain cases kept the conservative behavior.
- [Library tools](LIBRARY_TOOLS.md) measure usage, download checked editions and [restore an independent copy](PORTABLE.md). Tests exercise damaged backups, a restored Jawi edit with a custom cover and undo, and a 320 px shelf.

Hardware verification remains open. Keep the 100 MiB source limit and the single conversion worker. Source-page links that pass structural validation can still open the wrong screen. Investigate this next.
