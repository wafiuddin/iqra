# Iqra · AI project guide

Iqra (اقرأ) is a local PDF-to-EPUB and KEPUB converter. A reader should be able to drop in a PDF, download a readable book and review only the parts that need judgment. Aim for resizable prose, sensible chapter breaks, working navigation, intact illustrations and accurate credits. When reflow would lose content, preserve the page and explain why.

Use the [README](../README.md) for setup and user features, the [contract](../CONTRACT.md) for saved data and endpoints, and the [validation report](VALIDATION.md) for an example of checking an actual book. Check the implementation and tests when changing a behavior. Keep these references in sync.

## Start with the reader's problem

1. Identify the affected PDF pages, conversion settings and symptom. Check whether it appears in the source, saved blocks, preview, EPUB, KEPUB or several of them.
2. Reproduce with the built-in *The Moonlight Post Office* or a small synthetic PDF. For a private sample, work on a local copy. Reprocessing replaces chapter and text edits.
3. Fix the earliest stage where the result diverges. Use evidence such as text position, type size, repeated patterns and verified destinations. Avoid hard-coding a particular book, page number, publisher or name.
4. Add a regression test for the failure and a nearby case that should stay unchanged. Check the affected outputs and describe any remaining uncertainty.

## Where to work

The studio uses React, TypeScript and Vite. The Python backend uses FastAPI, Pydantic, PyMuPDF, Pillow and local Tesseract language data. Paths below start at the repository root.

| Concern | Start here | What to check |
| --- | --- | --- |
| Library, import, job state, edits | `backend/main.py`, `backend/storage.py`, `backend/worker.py` | Server lock, worker isolation, progress, recovery, stale exports |
| Bookshelf and samples | `frontend/src/Bookshelf.tsx`, `frontend/src/LibraryScene.tsx`, `frontend/src/library.css`, `backend/demo.py` | Match sample IDs to the shared SVGs in `frontend/src/brand/samples/`. Check favorites, filtered picks and saved views in `tests/browser/library.spec.cjs` and extraction in `tests/test_library_samples.py`. |
| PDF interpretation | `backend/extract.py`, `backend/print_layout.py` | Native lines, OCR, margins, page order, plates, notes and page-image fallbacks |
| OCR languages | `scripts/bootstrap_tools.py`, `backend/storage.py` | Automatic recognition uses installed English, Malay, Indonesian, Arabic and Jawi models. Both metadata and body OCR honor saved language choices. |
| Arabic and Malay Jawi | `backend/rtl_ocr.py`, `backend/rtl_worker.py` | A local helper reads line crops using Tesseract or the pinned Budaya Lab Kraken model. Keep logical Unicode order. The preview and both exports honor `ar` and `ms-Arab`. Preserve uncertain layouts. |
| Book structure | `backend/contents.py`, `backend/structured_text.py`, `backend/branding.py` | Printed contents, indexes, dates, lists, references and publisher artwork |
| Credits and covers | `backend/metadata.py`, `backend/covers.py`, `frontend/src/BookDiscovery.tsx` | Evidence, scan progress, user choices and network boundaries |
| Shared data and editor | `backend/models.py`, `frontend/src/types.ts`, `frontend/src/api.ts`, `frontend/src/App.tsx` | Strict request models, older books, draft state and saves |
| Preview | `frontend/src/ReaderPreview.tsx`, `frontend/src/reader.css` | Measured CSS columns, reading position, jumps, returns and footer clearance |
| Downloads | `backend/epub.py`, `backend/worker.py` | XHTML, spine, navigation, cover, links, validation and KEPUB transformation |

**When adding a block or field**, trace it through extraction, Pydantic validation, saved JSON, TypeScript, editor, preview and export. Unknown request fields are rejected. Keep older books readable when fields are absent. A preview fix in React does not change exported XHTML or CSS.

## Follow one book through the app

The React studio calls FastAPI on loopback. A PDF upload or demo queues extraction. The service runs PyMuPDF in a subprocess, validates the resulting chapters and prepares the assets before replacing the previous set. The default project directory is `.data/books/{id}/`. It contains `source.pdf`, `book.json`, `assets/` and `exports/`. Keep the original PDF unchanged.

| Action | Expected result |
| --- | --- |
| Import or demo | The book moves through `queued`, `processing` and `exporting`. Automatic export builds EPUB and adds KEPUB when kepubify is available. The UI reopens a saved sample by `Book.sample`. A direct POST to `/api/demo` always creates a fresh copy. |
| Detect from PDF | A separate scan updates suggestions. Keep edits in progress and let the reader choose which suggestions to apply. |
| Save edits or change a cover | Invalidate old downloads. A cover response must preserve unsaved metadata, text and typography in the current draft. |
| Reprocess | Rebuild from the PDF, replace extracted chapters and regenerate downloads. Retain saved metadata edits and custom cover pixels. |
| Export | Save pending edits, build and validate EPUB, then use kepubify for requested KEPUB output. Check each available download. |

Poll the book detail endpoint for chapters and job progress. The library list omits chapters. A book can return to `ready` after a failed job if usable chapters remain. Inspect `error`, `validation` and `exports` before reporting success. An EPUB can succeed even if KEPUB fails.

**Choose the right operation.** A change to PDF interpretation needs a fresh import or reprocessing. A packaging or typography change can use the existing chapters and a new export. A preview-only change needs a browser check. The production app serves `frontend/dist`, so rebuild it after frontend edits.

## Conversion decisions to preserve

| When the PDF contains… | Expected behavior and regression case |
| --- | --- |
| A half-title, late byline or outlined title | Keep searching until credible details, the end of the document or the time budget. Preserve wrapped subtitles and distinguish authors, editors and compilers. Keep publisher logos as artwork. |
| A mix of prose, scans and complex art | Prefer reliable native text, use local OCR when needed and preserve uncertain layouts as images in automatic mode. Explain OCR uncertainty and identify affected pages. A lower warning count alone is a poor measure of quality. |
| Repeated headings and changing page numbers | Check repeated position and style. Preserve a contents label or wrapped index number sharing a baseline with another entry. A white mask over hidden text needs evidence that the rendered sheet is blank. |
| Printed contents and indexes | Keep the printed label separate from the 1-based PDF destination and the current reader screen. Verify links against PDF destinations or unambiguous bookmarks. Leave unresolved or excluded targets readable. Preserve index column order and hanging indents. |
| Notes interrupting a sentence | Match superscripts to numbered small print. Keep continuations with their note, retain the body's reading order and support return navigation. Test an edit or chapter split that breaks the pairing. |
| Plates, timelines and references | Check upright orientation, caption pairing and the order of dates and events. Preserve ordinary prose near a caption. Keep bibliography entries separate and check wrapped addresses. |

For example, if the last index entry disappears, inspect the lines **before and after margin removal**. A correct index parser cannot recover a row that cleanup discarded. Exercise the full extraction path with a synthetic two-column page and a real footer, as in [the linked-layout tests](../tests/test_linked_layouts.py).

## Experience and privacy

- Keep instructions short, direct and friendly. Use **e-reader** in product copy and **EPUB** and **KEPUB** for formats. Preserve technical identifiers such as `koboSpan` and the `.kepub.epub` extension.
- Preserve the Arabic-only اقرأ SVG wordmark and the playful sample. Use the ivory, mist-blue, deep-blue and apricot palette with the existing 60/30/10 balance. Keep motion subtle and respect reduced motion. Check visible focus, keyboard and touch controls. The [README](../README.md#development-and-verification) explains how to regenerate the logo and contrast report.
- Reader preferences are separate from export settings. Restore a chapter, block and character offset after resizing or changing fonts. Check that the destination appears inside the visible reader column and clears the footer. Offscreen links can still exist in the DOM.
- PDF processing, OCR, uploads and storage stay local. Open Library lookups require an explicit search. Google Images opens a user-initiated search in a browser tab. Google Books support was removed. Preserve legacy saved cover pixels offline.
- Use synthetic examples in tests and public documentation. Exclude private books, extracted passages, identifying filenames, personal covers, library IDs, logs, screenshots of real projects and credentials from the public repository.

## Verify a change

Run commands from the repository root. For a fresh checkout, follow [Quick start](../README.md#quick-start). The setup script downloads dependencies and tools. On an existing installation, choose checks that exercise the change.

| Change | Useful tests |
| --- | --- |
| Native text, scans and fallback decisions | `tests/test_extraction.py`, `tests/test_layout.py`, `tests/test_press_ready_pdf.py`, `tests/test_publisher_mark.py` |
| OCR language selection and real raster scans | `tests/test_ocr_languages.py`, `tests/test_multilingual_ocr.py`, `tests/test_rtl_ocr.py` |
| Arabic and Malay Jawi direction and credits | `tests/test_rtl_metadata.py`, `tests/test_rtl_epub.py`, `tests/browser/rtl-reader.spec.cjs` |
| Layout and navigation | `tests/test_print_layout.py`, `tests/test_linked_layouts.py`, `tests/test_printed_structure.py`, `tests/test_semantic_epub.py` |
| Metadata and covers | `tests/test_subtitle_metadata.py`, `tests/test_metadata_scan.py`, `tests/test_covers.py`, `tests/browser/editor-credit.spec.cjs` |
| Job lifecycle and packaging | `tests/test_api.py`, `tests/test_epub.py`, `tests/browser/studio.spec.cjs` |
| Reader and visual changes | `tests/browser/reader.spec.cjs`, `tests/browser/contents.spec.cjs`, `tests/browser/footnotes.spec.cjs`, `tests/browser/branding.spec.cjs` |

Clear inherited library overrides for pytest so worker subprocesses use the fixtures' temporary directories. Review skips for missing OCR data, Java, EPUBCheck or kepubify.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR .venv/bin/python -m pytest -q -rs tests
npm --prefix frontend run build
```

### Browser tests in a separate library

Playwright creates and deletes test books in the server it targets. To keep a running library on port 8787 untouched, use the built frontend and a temporary FastAPI instance. In the first terminal, make sure port 5173 is free. Vite also uses that port and proxies requests to 8787.

```sh
iqra_tmp="$(mktemp -d)" && IQRA_DATA_DIR="$iqra_tmp" .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 5173
```

After that instance starts successfully, run the following in a second terminal. Browser writes are restricted to local origins on ports 5173 and 8787.

```sh
curl --fail --silent --show-error http://127.0.0.1:5173/api/health
IQRA_TEST_URL=http://127.0.0.1:5173 npm --prefix frontend run test:browser
```

Stop the temporary server with Ctrl+C when finished. For palette changes, run `node frontend/scripts/audit-palette.mjs` and review `frontend/palette-audit.json`.

### Check the actual ebook

For conversion changes, compare representative source pages with saved blocks, the preview and the XHTML in both archives. Check reading order, missing or duplicated lines, note pairs, captions and the chosen cover. Compare normalized text separately from punctuation, spacing and paragraph boundaries. Exercise contents and note jumps in both directions. Test narrow screens and large text.

Report which tests ran, which validator ran on each file and any remaining review notes. Structural checks inspect files, XML and internal links. EPUBCheck adds standards validation when installed. KEPUB also needs reading-position spans. Only claim device testing if someone actually opened the file on a physical e-reader.

## Repository handoff

Keep diffs focused and preserve unrelated work. Check `git status --short` and `git diff --check`. When asked to commit, use a concise subject such as `fix(reader): restore the reading position after a footnote`. Omit Jira IDs and `[NOJIRA]` in Iqra. Push only when requested and verify the remote commit.
