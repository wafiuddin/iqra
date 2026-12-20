# Iqra · AI project guide

Iqra (اقرأ) is a local PDF-to-EPUB and KEPUB converter. A reader should be able to drop in a PDF, download a readable book and review only the parts that need judgment. Aim for resizable prose, sensible chapter breaks, working navigation, intact illustrations and accurate credits. When reflow would lose content, preserve the page and explain why.

Use the [README](../README.md) for setup and user features, the [contract](../CONTRACT.md) for saved data and endpoints, and the [validation report](VALIDATION.md) for an example of checking an actual book. Check the implementation and tests when changing a behavior. Keep these references in sync.

## Start with the reader's problem

1. Identify the affected PDF pages, conversion settings and symptom. Check whether it appears in the source, saved blocks, preview, EPUB, KEPUB or several of them.
2. Reproduce with the closest [built-in sample](#built-in-comparisons) or a small synthetic PDF. For a private sample, work on a local copy. Reprocessing replaces chapter and text edits.
3. Fix the earliest stage where the result diverges. Use evidence such as text position, type size, repeated patterns and verified destinations. Avoid hard-coding a particular book, page number, publisher or name.
4. Add a regression test for the failure and a nearby case that should stay unchanged. Check the affected outputs and describe any remaining uncertainty.

## Where to work

The studio uses React, TypeScript and Vite. The Python backend uses FastAPI, Pydantic, PyMuPDF, Pillow and local Tesseract language data. Paths below start at the repository root.

| Concern | Start here | What to check |
| --- | --- | --- |
| Library, import, job state, edits | `backend/main.py`, `backend/storage.py`, `backend/worker.py` | Server lock, worker isolation, progress, recovery, stale exports |
| Ebook folder and reading shelves | `backend/ebook_folder.py`, `backend/delivery.py`, `backend/shelves.py`, `frontend/src/EbookFolder.tsx`, `frontend/src/ReadingShelf.tsx` | Keep copies separate from private projects, check stale settings and preserve resume anchors. See [the folder and shelf checks](#ebook-folder-and-reading-shelves). |
| Local queue | `backend/batch.py`, `frontend/src/ImportQueue.tsx` | Single worker, per-file outcomes, cancel and retry |
| Recovery and page retry | `backend/editions.py`, `backend/page_retry.py`, `frontend/src/PageRetry.tsx` | Isolation, cross-page joins, staged exports, undo |
| Review and text edits | `frontend/src/ReviewQueue.tsx`, `frontend/src/inlineEdits.ts` | Per-revision progress, formatting and linked references |
| Bookshelf and samples | `frontend/src/Bookshelf.tsx`, `frontend/src/LibraryScene.tsx`, `frontend/src/library.css`, `backend/demo.py` | Match sample IDs to the locally generated covers in `frontend/src/brand/samples/`. Check favorites, filtered picks and saved views in `tests/browser/library.spec.cjs` and extraction in `tests/test_library_samples.py`. |
| PDF interpretation | `backend/extract.py`, `backend/print_layout.py` | Native lines, OCR, margins, page order, plates, notes and page-image fallbacks |
| Scanned books with hidden text | `backend/scan_text.py`, `backend/scan_chapters.py`, `backend/scan_margins.py` | Hidden layer detection, full-page OCR, prose, printed navigation and folios |
| OCR languages | `scripts/bootstrap_tools.py`, `backend/storage.py` | Automatic recognition uses installed English, Malay, Indonesian, Arabic and Jawi models. Both metadata and body OCR honor saved language choices. |
| Arabic and Malay Jawi | `backend/native_rtl.py`, `backend/rtl_ocr.py`, `backend/rtl_worker.py` | A local helper reads line crops using Tesseract or the pinned Budaya Lab Kraken model. Keep logical Unicode order. The preview and both exports honor `ar` and `ms-Arab`. Preserve uncertain layouts. |
| Graphic books and sample PDFs | `backend/demo_graphic.py`, `backend/demo_rtl.py`, `backend/artwork/`, `scripts/build_sample_covers.py` | Compare source, extracted blocks, preview and both exports. Exercise native lettering and the rasterized middle sheet. |
| Book structure | `backend/contents.py`, `backend/contents_matching.py`, `backend/structured_text.py`, `backend/branding.py` | Printed contents, indexes, dates, lists, references and publisher artwork |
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
| Retry page | Close the selection over joined paragraphs and notes. Apply only the reviewed blocks after checking the saved version and new files. |
| Undo rebuild | Restore the previous saved chapter data, assets, valid downloads and browser anchor. The undo point is consumed. |
| Export | Save pending edits, build and validate EPUB, then use kepubify for requested KEPUB output. Check each available download. |

Poll the book detail endpoint for chapters and job progress. The library list omits chapters. A book can return to `ready` after a failed job if usable chapters remain. Inspect `error`, `validation` and `exports` before reporting success. An EPUB can succeed even if KEPUB fails.

**Choose the right operation.** A change to PDF interpretation needs a fresh import or reprocessing. A packaging or typography change can use the existing chapters and a new export. A preview-only change needs a browser check. The production app serves `frontend/dist`, so rebuild it after frontend edits.

## Conversion decisions to preserve

This is the conversion regression history. Each row pairs an observed failure or edge case with the behavior a fix must preserve. Test names refer to files under `tests/`. Keep every applicable row in play when working on a new book. A passing validator alone cannot detect missing text or artwork.

**When fixing another PDF**, add the symptom, evidence, fallback and regression test here. Run the existing cases that share the affected code as well as the new case. If a rule has to change, explain why, keep a fixture for the earlier failure and check the new behavior against both sources. Never tune a rule to a sample name, filename, publisher, language tag alone or fixed page number.

### Earlier fixes for title pages, scans and print layouts

| Failure to guard against | What must survive | Regression tests |
| --- | --- | --- |
| Empty opening sheets, a half-title or plausible title with a missing author stopped discovery too early | Search past page 3, including page 12 and end-of-file cases. Use credible embedded values, recover outlined text even above a readable footer and report a timed-out search as incomplete. Keep low-confidence guesses distinct. A later chapter or preface sentence cannot displace a credible title. | `test_metadata.py`, `test_metadata_scan.py`, `test_rtl_metadata.py` |
| Narrow subtitle fragments disappeared or the editor became the author | Join wrapped title lines using printed position and type, including short connectors and overlapping font boxes. Keep explicit authorship ahead of compiler credits. Preserve editor or compiler roles through export until the name changes. | `test_subtitle_metadata.py`, `test_epub.py`, `browser/editor-credit.spec.cjs` |
| A damaged search layer truncated a right-aligned title and misspelled a contributor | Use the shared right edge of stacked display lines, subtitle and credit. Retry a noisy invisible layer over a full scan only when OCR is enabled. Require two matching display rows, adequate text coverage and corroborating name tokens before accepting a replacement. Keep unlabelled credits tentative. | `test_scan_metadata.py` |
| A publisher wordmark became a chapter heading or byline | Keep an outlined title-page logo as one publisher image with its original aspect ratio and role. Allow ordinary native publisher text. Respect the image switch and whole-page preservation. | `test_press_ready_pdf.py`, `test_publisher_mark.py` |
| OCR damaged good text or silently lost a page | Prefer reliable embedded words. Honor explicit OCR mode and language for metadata and body. Use the installed automatic subset of English, Malay, Indonesian, Arabic and Jawi. Preserve unreadable sheets if recognition is off, unavailable, uncertain or fails. Keep page-specific `ocr_review` reminders distinct from engine failures. | `test_extraction.py`, `test_ocr_languages.py`, `test_multilingual_ocr.py`, `test_rtl_ocr.py` |
| Arabic and Jawi scans lost dots, digits, reading direction or credits | Route Arabic to local Tesseract and Malay Jawi to the separate Kraken model using script and language evidence. Keep explicitly selected models, right-edge wraps, logical word order, distinctive letters, marked bylines and a review note. Reject unsupported or ambiguous layouts in Auto. | `test_rtl_ocr.py`, `test_rtl_metadata.py`, `test_rtl_epub.py`, `browser/rtl-reader.spec.cjs` |
| Cleanup removed real text or left production slugs | Require margin, repetition, style or folio-sequence evidence. Keep years, dates, large headings, bottom index entries and contents labels on shared baselines. Handle rotated and off-page print marks separately. Check visible pixels before suppressing a covered blank sheet. | `test_layout.py`, `test_print_layout.py`, `test_press_ready_pdf.py`, `test_linked_layouts.py` |
| Broken words, swapped columns or paragraphs fused at page boundaries | Reunite same-baseline fragments, expand ligatures without stripping accents, honor switchable dehyphenation and read down each column. Use line width, indentation and the previous page edge for continuations. Retain intentional short paragraphs, bullets, numbers, emphasis and superscripts. | `test_extraction.py`, `test_layout.py`, `test_press_ready_pdf.py` |
| Tables, formulas, stanza breaks or art vanished during reflow | Auto keeps complex pages as images. Explicit reflow warns where structure is uncertain. Distinguish short dialogue from verse. Preserve every selected sheet in facsimile mode. Use absolute source page numbers for ranges. | `test_layout.py`, `test_extraction.py`, `test_contents.py` |
| Printed contents produced fake chapters, broken labels or guessed links | Keep wrapped titles, leaders, roman labels, indentation and continuations together. Separate printed folio, 1-based PDF page and reader screen. Prefer explicit PDF destinations and unique bookmarks. For missing links require the exact heading and a second numbering signal. Leave excluded and unresolved labels readable. Preserve the sheet if entries or illustrations are unaccounted for. | `test_contents.py`, `test_linked_layouts.py`, `test_semantic_epub.py`, `browser/contents.spec.cjs` |
| Index rows vanished at the footer or changed columns | Check raw lines before margin removal. Preserve final entries, references, cross-references and hanging wraps separately from indented subentries. Check the reader and both archives. | `test_linked_layouts.py`, `test_contents.py`, `test_semantic_epub.py` |
| Photo captions swallowed prose and dates became page numbers | Pair each upright plate with its caption. Keep adjacent prose separate. Preserve complete dates, original dashes, events, diary headings, roster pairs, bibliography wraps, URLs and emphasis. Ordinary years and columns need independent evidence before restructuring. | `test_print_layout.py`, `test_structured_text.py`, `test_printed_structure.py`, `test_press_ready_pdf.py` |
| Footnotes interrupted body sentences or left broken links | Pair superscripts only with supported small-print notes. Require evidence for continuations. Preserve unmatched markers visibly. Recheck forward and return links after edits and chapter splits. | `test_print_layout.py`, `test_epub.py`, `browser/footnotes.spec.cjs` |

### Scanned books with a damaged search layer

- **Hidden text.** Sample only the selected range. Require multiple damaged invisible layers over page-sized images and English word evidence. Honor language overrides, OCR off, forced recognition and preserved layouts. Check artwork against the original boxes before rereading the whole page. Require sufficient length and word overlap. Keep uncertain sheets, title art and diagrams intact in Automatic. A white preview alone cannot establish a blank page. Confirm every original image pixel, retain source previews and respect cleanup settings. See `test_scan_text.py`.
- **Corroborating OCR.** Dotted abbreviations, sites and decorative punctuation alone do not justify book-wide recovery. For an accepted replacement, use the old layer to check narrow recognition errors such as a closing bracket in place of a final letter, a vertical stroke in place of a pronoun or two names joined at a capital. Require one supported alternative and an adjacent word in the original. Keep editorial brackets, existing word pairs and ambiguous readings. Never use names or phrases from an uploaded book as a correction list. See `test_scan_text.py`.
- **Uncertain scan lines.** On accepted English retries only, check at most four suspect lines per page at two resolutions. Restore spaces only with adjacent-word evidence from the hidden layer and a matching local reading. For stray strokes require agreement between readings and surrounding words. Keep unresolved readings visible in `scan_text_review`, separate from the ordinary OCR reminder. See `test_scan_review.py`.
- **Chapters.** Ignore dense sequential scanner page IDs while keeping real outline entries. Recover printed contents rows by baseline. Require unique isolated headings, corroborating printed numbering offsets and forward order. Keep conflicting or ambiguous entries unlinked. Only coalesce heading fragments that account for the entire matching opening. Check both exports and the preview. See `test_scan_chapters.py`.
- **Margins.** Require nearby pages with consistent printed number offsets before removing noisy alternating scan headers. Keep real openings, captions, numbered prose, contents, index rows and sparse artwork. Turning off cleanup retains the original rows. See `test_scan_margins.py`.
- **Reading order.** Reassemble overlapping fragments left to right on a shared baseline. Use local type size, line pitch, margins and whitespace to distinguish wraps from paragraphs and subheads. Keep speaker changes distinct, preserve hanging bibliography lines and link a lone asterisk only to a detached smaller note with exactly one matching reference. Keep the star visible and reserve the numeric suffix `-0` for its link. See `test_scan_text.py` and `test_print_layout.py`.

### Digital book layouts

- **Title suggestions.** Remove a separate trailing file service domain from an embedded title only when the filename repeats the exact host, it looks like a document service and a multiword title remains. Keep ordinary domains in titles. Never rewrite saved edits. See `test_metadata.py`.
- **Nested chapters and linked contents.** Preserve genuine shallower bookmarks. Require forward contents links and matching prominent printed headings before promoting nested bookmarks. Allow only link underlines and a heading separator fully explained by the linked text. Keep unresolved artwork and actual tables intact. Combine a part label and title only when both agree with the same destination and outline. See `backend/contents.py`, `backend/page_layout.py`, `test_linked_contents.py` and `test_page_layout.py`.
- **Opening pages.** Reattach a large initial using size, position and the surrounding prose. Keep a small chapter graphic with its heading through the editor, reader and exports. Rejoin centered bold subheads when the line wraps on the next page and preserve the source span. Keep sequential hanging endnotes separate. See `backend/openings.py`, `test_openings.py` and `browser/chapter-mark.spec.cjs`.
- **Drawn bullets and frames.** Confirm recurring filled circles beside text before making list items. Protect repeated centered list headings even when the list starts overleaf. A page containing only the clipped bottom edge of a continued box may be omitted with cleanup in Automatic. Keep complete drawings, real text, links and annotations. See `test_page_layout.py`.

### Automatic page checks

- **Reading order and text loss.** In `backend/quality.py`, compare row identities before and after sorting. Restore geometric order if sorting loses or repeats a row. Compare ordinary paragraphs with the accepted lines in sequence, ignoring wrap punctuation, spacing and case. Retain combining marks and digits. Only structured rows can reorder labels, subject to character, number and local sequence checks. Prefer simple paragraphs when rich formatting fails, then keep individual lines with their runs. Never silently accept a partial result. See `test_quality.py`.
- **Unrepresented sheets.** Clear paragraph continuation on an empty candidate so an adjacent text span cannot hide a gap. Account for selected source pages using block spans and explicit omissions. Restore a missing sheet as an image in physical order before attaching chapter endnotes. A failed OCR attempt on a page with native text cannot establish a blank sheet, even in explicit reflow. Preserve sparse, centered display scans in Automatic while respecting RTL recognition and existing scan handling. See `test_quality.py` and `test_scan_text.py`.
- **Numbered openings.** A chapter mark followed by a heading already supplies the visible title. Suppress the extra preview title even when the outline also includes a number. Keep the mark, heading and opening text together at phone and desktop widths. See `browser/chapter-mark.spec.cjs`.
- **Scope.** The comparison starts from accepted lines after cleanup. It cannot certify OCR accuracy, every link or the original reading order. Check the source, saved chapters, paginated reader and both downloads independently. Keep repairs evidence-based and local to the affected page.

### Saved projects, reader and export

| Failure to guard against | What must survive | Regression tests |
| --- | --- | --- |
| Rescanning, changing covers or a failed job erased work | Suggestions merge alongside edits. Retain selected pixels offline, allow PDF restoration, invalidate stale exports and keep prior content on failed reprocessing. A successful rebuild retains one undo point for the saved edition. An interrupted worker must never recreate a deleted book. | `test_metadata_scan.py`, `test_covers.py`, `test_api.py`, `browser/cover-providers.spec.cjs` |
| Duplicate chapter headings, missing images or invalid package links | Escape edits, preserve IDs, labels and references, fail clearly on missing images, keep each original heading once and validate both archives. Check kepubify reading-position spans and reading order against EPUB, including any added title sheet. | `test_epub.py`, `test_semantic_epub.py`, `test_rtl_epub.py` |
| The footer overlapped the last line or a jump landed offscreen | Measure the visible column after fonts and images load. Restore the chapter, block and character anchor after resizing or changing type size. Test mobile, note returns, contents links and the actual visible destination. Exclude a separate cover from chapter numbering. | `browser/reader.spec.cjs`, `browser/contents.spec.cjs`, `browser/rtl-reader.spec.cjs`, `browser/studio.spec.cjs` |

### Native Arabic, Jawi, comics and manga

| Failure to guard against | What must survive | Regression tests |
| --- | --- | --- |
| Selectable Arabic and Jawi became images with zero editable words | Check native Unicode mappings and horizontal glyph positions before reflow. Reassemble fragments on a shared baseline, keep marks with their letters, restore numeric and Latin runs in logical order and preserve punctuation. Use the same validated lines for late credits. Auto keeps doubtful mappings, overlapping rows and columns as images. | `test_native_rtl.py`, `test_demo_rtl.py` |
| RTL paragraphs split mid-sentence or a short final line aligned to the left | Use the right margin, line spacing, width and page-edge evidence. Keep paragraph boundaries. Respect explicit script subtags and Latin paragraphs. Keep the bundled Noto Naskh Arabic font and license in reflowable Arabic-script exports and use the same face in the preview. | `test_demo_rtl.py`, `test_rtl_epub.py`, `browser/rtl-reader.spec.cjs` |
| Flattened Arabic pages switched to the Jawi recognizer | Repeated confusion between غ and ڠ alone can mislead the automatic selector. Weigh distinct Arabic forms against Jawi letters and Malay words. A weak, excluded page number must not veto good prose. Retained low-confidence lines and uncertain segmentation still require fallback. | `test_rtl_selection.py`, `test_rtl_ocr.py`, `test_demo_rtl.py` |
| Scanned paragraphs gained extra headings or line breaks | Look for two recurring distances between line centers at the same right margin. Dots and diacritics change ink-box heights. A tall, right-aligned body line alone is insufficient evidence for a centered subheading. A first heading matching the page’s top-level bookmark keeps level 1. | `test_rtl_ocr.py`, `test_demo_rtl.py`, `test_structured_text.py` |
| A linked Arabic heading lost its top edge or a cover produced a blank opening screen | Reserve enough line height for Naskh marks at a column boundary, even after a contents jump. Isolate the cover from prose margins and line height, including KEPUB wrappers. At 758 × 1024 the first screen must contain the complete cover and the next screen the opening text. | `browser/rtl-reader.spec.cjs`, `test_demo_rtl.py`, `test_epub.py` |
| OCR dismantled speech bubbles and clipped panel edges | Recognize panel rules and distributed ink or dense artwork before automatic body OCR. Guard captioned photos, masked sheets and ordinary text scans. Retain the full sheet, including lettering and borders, and report `illustrated_pages`. Never use the sample ID to choose a conversion mode. | `test_demo_graphic.py`, `test_illustrated_editions.py`, `test_multilingual_ocr.py` |
| Two comic pages shared a screen or a landscape screen stretched the artwork | Only uncaptioned full-page image blocks qualify for a fixed edition. Use one pre-paginated XHTML viewport per sheet, its actual dimensions and no synthetic spreads. Preserve the first cover once, interior pages and edited captions. Check aspect ratio, horizontal centering and fit in both formats. Keep explicit text alignment on the body for engines that ignore flex centering. Stream image assets into the archive to bound memory use. Keep mixed books reflowable. | `test_illustrated_editions.py`, `test_epub.py` |
| English-dialogue manga turned the wrong way | Apply the explicit Page turns setting, then the PDF viewer direction for preserved books, then the language default. Never reorder physical pages or change text direction just to turn pages. Keep arrows, taps, swipes, zoom, saved page and PDF comparison synchronized. The source pane must include the bottom panel without clipping. | `test_illustrated_editions.py`, `browser/studio.spec.cjs`, `browser/rtl-reader.spec.cjs` |

### Built-in comparisons

Use **Samples** to open a local example and compare the PDF with the current edition. A saved example may contain reader edits or an earlier conversion. For a fresh comparison use a temporary library or POST a new copy with `/api/demo?sample=...`. Never reprocess someone’s saved copy to refresh a test. The UI reuses projects by `Book.sample` and exposes source and available downloads. Browsing or filtering examples alone creates no projects.

| Sample keys | Expected result |
| --- | --- |
| `moon`, `tide`, `cloud`, `garden` | Keep all four earlier English stories editable with their original matching covers. Exercise the default demo and saved editions. |
| `arabic`, `jawi` | The covers remain artwork. Pages 2–4 have three headings and twelve paragraphs per book. Compare each against the authored strings, saved blocks and both ebook formats. Check `ar` and `ms-Arab` respectively. These are searchable PDFs. For OCR, flatten the pages at 200 dpi as in `test_flattened_story_uses_automatic_ocr_and_preserves_paragraphs` and keep the review reminder. |
| `comic`, `manga` | Four illustrated sheets each, including a raster interior. Compare every region of every page with the source. Check left-to-right comic and right-to-left manga on portrait, narrow and landscape screens. |

After changing the new source artwork or stories, regenerate their shelf thumbnails with `.venv/bin/python scripts/build_sample_covers.py` and rebuild the frontend. Keep sample text and artwork original. The normal extraction and export paths produce the downloadable files. Keep earlier examples, matching covers, filtered Surprise me picks and saved copies covered by `test_library_samples.py`, `browser/library.spec.cjs` and `browser/studio.spec.cjs`.

For focused conversion checks run the sample and OCR cases first, then exercise the broader suite below. The [comparison record](VALIDATION.md#built-in-sample-books) documents what was measured.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR .venv/bin/python -m pytest -q -rs \
  tests/test_library_samples.py tests/test_native_rtl.py tests/test_rtl_selection.py \
  tests/test_rtl_ocr.py tests/test_rtl_epub.py tests/test_demo_rtl.py \
  tests/test_demo_graphic.py tests/test_illustrated_editions.py
```

### Studio safeguards

**Page review** — Keep general messages visible, group each page once, and prioritize failures over routine recognition notes. Changing the revision resets the review list. Saving or exporting alone must preserve it. `tests/browser/review.spec.cjs` and `tests/test_api.py`.

**Small text corrections** — Use `inlineEdits.ts` to preserve styling outside a single changed range. Partially changing a superscript marker breaks its link. Keep the note readable, flag the change before save and let the reader restore the saved text. Never attach runs with mismatched text. `tests/browser/inline-edits.spec.cjs` checks mixed scripts, Unicode, changed markers and the two exported archives.

**Rebuild recovery** — Keep the original assets, custom cover, validation and matching downloads together until a successful publish. Recover interrupted swaps on startup. Restore the browser anchor by revision. Never recreate links from stale files. See `test_editions.py` and `browser/editions.spec.cjs`.

**Sample and device checks** — Use the isolated sample checker to compare the original PDFs, saved blocks, packaged text, links, artwork and rendered pages. Never substitute a software result for a physical device check. See `scripts/check_samples.py` and [device checks](DEVICE_CHECKS.md).

**Illustrated prose** — Require repeated line spacing and geometry evidence before joining a sentence alongside a picture. Preserve dialogue starts, real gaps, caption structure, original emphasis and dehyphenation settings. Do not apply this rule to OCR, multiple columns or Arabic prose. See `test_wrapped_prose.py`.

**Retry a PDF page** — Track `source_end_page` on merged paragraphs and continued footnotes. Expand the review group over shared paragraphs and notes. Refuse empty, scattered or cross-chapter replacements and spans over eight pages. Keep unaffected blocks, metadata and settings unchanged. Preserve unambiguous contents destinations and never rescan the book for metadata during retry. Generate downloads in staging before publication. See `test_page_retry.py` and `browser/retry.spec.cjs`.

**Printed contents links** — Match unique normalized titles against headings in the upper half of a native text page. Require a matching printed label or a consistent ordered pair of offsets. Keep Roman and decimal sequences separate. Conflicting evidence, repeated titles, OCR or missing geometry must not produce inferred links. Scope the warning to unresolved contents sheets. See `test_contents_matching.py`, `test_contents.py` and `browser/contents.spec.cjs`.

**Difficult scans** — A weak scan can justify bounded local OCR trials. Preserve readable native layers and strong first results. Do not replace protected names, numbers or marks during deskew. Never count clipped title-band fragments twice. Retain the full original sheet for untrustworthy sideways results and keep the review note. See `test_scan_cleanup.py`, `browser/scan-cleanup.spec.cjs` and the validation report for the opt-in command.

**Comic and manga spreads** — Do not auto-split art. Crop the preserved JPEG once at the selected percentage from the left, default 50. The two PNGs must reproduce every column exactly once, including at odd widths. Invalidate the proposal after a divider change. Reorder just the adjacent pair for RTL. Save the block ID with the PDF position. Never reverse the spine or silently split a cover. See `test_spreads.py` and `browser/spreads.spec.cjs`.

**Multi-book import** — Keep multi-file selection and drop paths equivalent. Use the existing one-worker limit and independent uploads, each with the same size limit. Stage before publishing under the cancellation lock. Keep the source of accepted jobs, even on restart. Pause only unsent uploads. Keep queue dismissal separate from book deletion. A rejected upload stays in the browser session. See `test_batch.py` and `browser/batch.spec.cjs`.

## Additional regression checks

- [Older books](LONG_BOOKS.md) need bounded reconstruction, explicit approval on uncertain boundaries and retention of unrelated review decisions after a local retry. Never promote a partial scan to whole-book evidence. See `test_long_books.py`.
- Keep [OCR line review](OCR_REVIEW.md) opt-in, exact and versioned. Compare source crops, preserve marks and names and only patch unambiguous text into a draft. Test the five languages and the full scan matrix. Matching OCR trials can both be wrong.
- [Mixed tables](TABLES.md) require one verified grid, a caption, exact cell coverage and unambiguous columns. Preserve unclear sheets. Check the crop, reading order, links and caption in both files and at phone width.
- **File preview** reads only current validated files, in a separate process, with the reader position intact. Keep fixed sheets on their own spine documents. See `test_screens.py`.
- [Library tools](LIBRARY_TOOLS.md) must exclude incomplete exports. [Restoring](PORTABLE.md) an untrusted archive uses fresh IDs, validates only known members, rebuilds exports and publishes atomically. Never overwrite a project. Keep all temporary archives private. See `test_portable.py` and `test_collection.py`.

See the [iteration log](ITERATIONS.md) for baseline measurements, verification and limitations.

## Experience and privacy

- Keep instructions short, direct and friendly. Use **e-reader** in product copy and **EPUB** and **KEPUB** for formats. Preserve technical identifiers such as `koboSpan` and the `.kepub.epub` extension.
- Preserve the Arabic-only اقرأ SVG wordmark and the playful sample. Use the ivory, mist-blue, deep-blue and apricot palette with the existing 60/30/10 balance. Keep motion subtle and respect reduced motion. Check visible focus, keyboard and touch controls. The [README](../README.md#development-and-verification) explains how to regenerate the logo and contrast report.
- Keep `ConversionCard.tsx` mounted across progress updates. Display the current worker stage and percentage independently of animation frames. Export starts its own percentage. The complete SVG in `ReadingScene.tsx` must work even if the local Lottie chunk fails. Load `brand/pageTurn.ts` only when motion is allowed, pause the player in a hidden tab and destroy it on exit. Give every path its own tangent arrays because Lottie mutates them. Check the full turn, pause control and live motion preferences in `browser/conversion.spec.cjs`.
- Reader preferences are separate from export settings. Restore a chapter, block and character offset after resizing or changing fonts. Check that the destination appears inside the visible reader column and clears the footer. Offscreen links can still exist in the DOM.
- PDF processing, OCR, uploads and storage stay local. Open Library lookups require an explicit search. Google Images opens a user-initiated search in a browser tab. Google Books support was removed. Preserve legacy saved cover pixels offline.
- Use synthetic examples in tests and public documentation. Exclude private books, extracted passages, identifying filenames, personal covers, library IDs, logs, screenshots of real projects and credentials from the public repository.

## Verify a change

Consult the [roadmap](ROADMAP.md) for current priorities and acceptance checks. Keep the [physical e-reader checklist](DEVICE_CHECKS.md) separate from the browser and software renderer results. Run the extended scan set and sample comparisons when extraction or packaging changes.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR IQRA_SCAN_MATRIX=1 .venv/bin/python -m pytest -q -s tests/test_scan_cleanup.py -k automatic_matrix
.venv/bin/python scripts/check_samples.py
```

Run commands from the repository root. For a fresh checkout, follow [Quick start](../README.md#quick-start). The setup script downloads dependencies and tools. On an existing installation, choose checks that exercise the change.

| Change | Useful tests |
| --- | --- |
| Native text, scans and fallback decisions | `tests/test_extraction.py`, `tests/test_layout.py`, `tests/test_press_ready_pdf.py`, `tests/test_publisher_mark.py` |
| OCR language selection and real raster scans | `tests/test_ocr_languages.py`, `tests/test_multilingual_ocr.py`, `tests/test_rtl_ocr.py`, `tests/test_rtl_selection.py` |
| Arabic and Malay Jawi direction and credits | `tests/test_rtl_metadata.py`, `tests/test_rtl_epub.py`, `tests/browser/rtl-reader.spec.cjs` |
| Built-in examples and page fidelity | `tests/test_library_samples.py`, `tests/test_native_rtl.py`, `tests/test_demo_rtl.py`, `tests/test_demo_graphic.py`, `tests/test_illustrated_editions.py`, `tests/browser/library.spec.cjs`, `tests/browser/studio.spec.cjs` |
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

Use a single Playwright worker for each temporary library. Separate shards sharing one server can add or delete projects while another case compares the entire shelf. If a case fails, reproduce it in a fresh library with the same assertions.

Stop the temporary server with Ctrl+C when finished. For palette changes, run `node frontend/scripts/audit-palette.mjs` and review `frontend/palette-audit.json`.

### Check the actual ebook

Keep an independent copy of the nine generated sample books before changing conversion code. [Compare both releases](VALIDATION.md#compare-two-releases) with `python -m scripts.compare_samples`. Investigate screen and link differences against the PDF even when the new EPUB and KEPUB agree with each other. Never use a reader's library or personal books as the reference kit.

For conversion changes, compare representative source pages with saved blocks, the preview and the XHTML in both archives. Check reading order, missing or duplicated lines, note pairs, captions and the chosen cover. Compare normalized text separately from punctuation, spacing and paragraph boundaries. Exercise contents and note jumps in both directions. Test narrow screens and large text.

Report which tests ran, which validator ran on each file and any remaining review notes. Structural checks inspect files, XML and internal links. EPUBCheck adds standards validation when installed. KEPUB also needs reading-position spans. Only claim device testing if someone actually opened the file on a physical e-reader.

## Repository handoff

Keep diffs focused and preserve unrelated work. Check `git status --short` and `git diff --check`. When asked to commit, use a concise subject such as `fix(reader): restore the reading position after a footnote`. Omit Jira IDs and `[NOJIRA]` in Iqra. Push only when requested and verify the remote commit.

## Download destinations

Keep visible-layout, empty page markers as the first child of the target text block, list item or figure. A marker outside the block or hidden with CSS can pass EPUBCheck and open the wrong screen. Set explicit block display on footnotes, figures and captions. In `test_destination_screens.py`, check the actual words and image on the resolved page. Run `scripts/check_samples.py` for the eight render sizes and use `--save-to` for the extra linked-note book.

[File preview](FILE_PREVIEW.md) resolves labels from the page list. Preserve shared destinations for continued paragraphs, the owning chapter fallback in older books and the preview request queue. Browser cancellation cannot release an active server render lock. Test rapid reopen and the reader position after a note round trip.

## Printed words at a wrap

Keep [word joins](WORD_WRAPS.md) separate from layout detection. Only consume a discretionary mark at a confirmed wrap. Do not remove repeated words’ hyphens, hard hyphens, URL punctuation or range punctuation. Require unambiguous native evidence for an ordinary printed compound. Do not learn spellings from OCR. Keep note IDs, inline style boundaries and source spans. Never serialize temporary spelling evidence. Test literal punctuation and spaces in both formats with `test_word_wraps.py` and `test_wrap_boundaries.py`.

## Interior art used as a cover

Deduplicate a PDF cover only when the first reading block matches its page and full-sheet image and has no caption. Remove that occurrence alone. Preserve interior copies, alternate covers and single-page books. See [the map regression](COVER_CONTENT.md). Test the actual source destination and image in both downloads. An EPUBCheck pass alone missed this failure.

## Check downloads against saved content

Call [the content comparison](EXPORT_CHECKS.md) after format validation and before adding each export URL. Match blocks independently in spine order, including repeated art and printed labels. Do not verify against the same generated XHTML used to write the book. Keep image reads bounded. Never include private phrases or paths in mismatch messages. Preserve a verified EPUB on direct KEPUB failure, and the whole prior edition on a failed staged replacement. See `test_fidelity.py`, `test_export_checks.py` and `test_editions.py`.

## Ebook folder and reading shelves

Read [the library guide](READING_LIBRARY.md) and [API contract](../CONTRACT.md#optional-ebook-folder). User-selected destinations hold finished reading copies. Keep the managed project tree, original PDF, backup, notebook and private settings separate. The chooser is a draft until saved. Never launch a real picker from a test. Exercise real writes only below a temporary root with a separate temporary library.

- Capture the folder revision when a conversion is queued. Copy only validated, currently advertised formats after publication, including batch acceptance and approved corrections. Skip previews, pending batches, samples, undo and private notebook jobs. Never hook copying into `prepare_exports`, which also builds unpublished and private files.
- Avoid the main server lock during folder I/O. Keep the book busy through automatic delivery and reject stale manual requests. Keep the approved edition usable even when a destination is unplugged, replaced, full or changed. Confirm directory identity, reject symlinks, preserve the earlier bytes and serialize concurrent copies of the same title, including the fallback for volumes without hard links. Don't blindly recreate a missing mount point.
- Collection membership and manual status use a separate versioned `shelf.json`. They survive rebuild and undo without changing the book timestamp or its downloads. A shelf read failure must not remove the book from the list. Bulk copying requires explicit opt-in and a snapshot of eligible book IDs and versions. A reconnect and retry must clear obsolete warnings.
- Keep reader activity separate from the exact text and spread anchors. Do not mark the initial conversion preview or a resize as reading. Record intentional visits and turns without storing quotations. Ignore a stale extraction revision. Enter focus once from Read or Resume and release it on exit. At 320 pixels keep card controls inside the card and notifications clear of dialogs.
- Run `test_ebook_folder.py`, `test_library_delivery.py`, batch, edition and notebook tests. Run `browser/reading-library.spec.cjs`, `browser/focus-reading.spec.cjs`, library, reader and export specs. Compare real saved files with the downloads. See [iteration 46](VALIDATION.md#iteration-46-checks).

## Export quality

Keep [quality](EXPORT_QUALITY.md) at the packaging step. Use the saved chapters and original assets for every export, including switching back to Original quality. Do not run extraction, edit the PDF or write optimized files into the project assets. The full font and original images remain available. For older settings, identify existing downloads as Original and default a new export to Balanced. The notebook computes its own character set.

- **Naskh.** Include headings, labels, alt text, metadata, normalization variants, combining marks and joining controls. Keep layout features, licensing and a full-font fallback. Compare the actual rendered letters with the full face in both formats. See `test_font_subset.py` and `test_inline_naskh.py`.
- **Images.** Preserve dimensions and compare local detail after JPEG encoding. Global averages missed sparse print in the column tests. Keep Balanced's sparse-page guard for both light and dark backgrounds. Preserve tables, custom covers and PNG halves. Compact may optimize a PDF cover. Never derive a subsequent export from a previous JPEG. Keep approval digests scoped to a single job and check both finished archives. See `test_image_quality.py`, `test_illustrated_editions.py` and `test_optimized_assets.py`.
- **Duplicate art.** Check content before sharing a member. Keep captions, descriptions, positions, cover roles and occurrence counts. File preview identifies a spread from the adjacent left and right filenames. Do not merge identical split halves. Test both directions with blank halves and a repeated sheet. See `test_spreads.py` and `test_illustration_layout.py`.
- **Sizes.** Estimate the saved version only. Count shared artwork once. Sample up to five eligible body images by size and check the PDF cover separately. Measure only downloads advertised by the current edition. Recheck the version after the estimate and allow export when estimates fail. Exercise older books, dirty drafts, missing KEPUB support and phone widths with `test_export_quality.py`, `test_export_sizes.py` and `browser/export-quality.spec.cjs`.

Keep exact screen comparisons for Original quality. For optimized books, investigate each changed screen, compare artwork with the source in tiles and verify text, dimensions and destinations separately. The [iteration 45 record](VALIDATION.md#iteration-45-checks) explains the observed differences.

## OCR differences

Highlight complete differing words in the two readings so Arabic joining and vowel marks stay intact. Keep display markup out of corrections. Apply only explicit choices to the current draft. Verify cancellation, the unchanged PDF, the remaining paragraphs and both files after a one-word change at phone width. See `browser/line-review.spec.cjs`.

Keep the optional Arabic final hamza comparison out of automatic extraction. Require matching aligned readings, a trusted Arabic crop, exactly one supported final-letter substitution and no changes elsewhere. Leave Jawi, unrelated numbers and names intact. Test up to three local crop readings only in explicit review. Withhold uncorroborated initial I to l substitutions on Indonesian text. See [the Arabic controls](OCR_REVIEW.md#arabic-controls) and `test_line_review_hamza.py`.

## Search without changing the book

[Find in book](FIND.md) searches the current draft in memory. Keep normalized search strings out of the editor. Map matches to the exact chapter, block and raw UTF-16 offsets, including harakat, ligatures, emoji and inline styles. A PDF page can have multiple chapters. Restore the exact anchor, retain existing note and contents navigation, and never send or store the query. Run `browser/find-in-book.spec.cjs`, `browser/reader.spec.cjs` and `browser/rtl-reader.spec.cjs`.

## Rotated native text

Check the displayed baseline, not just PDF rotation metadata. Transform every row before grouping only when all directions and text-only safety checks agree. Keep ambiguous rotated sheets intact, including the margins if display coordinates are unresolved. Preserve scan cleanup, RTL, mixed graphics, links and mode overrides. See [rotation checks](ROTATION.md), `test_rotated_prose.py` and `browser/rotated-prose.spec.cjs`.

## Unequal columns

Word counts can pass on interleaved newspaper articles. Keep the centered layout check first. Require a measured gap, enough native prose on both sides and aligned margins over a shared vertical span before using [unequal columns](COLUMNS.md). A short local heading stays in its column. Preserve ambiguous full-width interruptions in automatic mode. Check paragraph order, emphasis, the saved page image when used, both downloads and the first right-column search result. Run `test_uneven_columns.py`, `test_column_guards.py` and `browser/uneven-columns.spec.cjs`.

## Newspaper section headings

Reflow [separate pairs of columns](COLUMNS.md) only with clear space above and below a wide heading and independent gutters on both sides. Account for text and emphasis in both regions. Unresolved crossings and sidebars stay as sheets. Check `test_column_sections.py`, `test_uneven_columns.py`, `test_column_guards.py` and `browser/column-sections.spec.cjs`.

## Comparing a range of pages

[Preview changes](PREVIEW_CHANGES.md) must use saved settings on a temporary copy. Compare ordered blocks, styles, image bytes and note links, and close the affected range over both old and new joins. Keep changes unchecked and reject stale tokens. Validate both downloads before publishing. Test expiry, cancellation, an interrupted apply, the 100-page edit and undo, 99 retained reviews and a changed draft with `test_preview_changes.py` and `browser/preview-changes.spec.cjs`.

## Reader focus after a jump

Run the Find jump after the modal has restored focus. A highlight alone does not prove that the reader is visible. Check keyboard focus and viewport visibility at a phone width in `browser/uneven-columns.spec.cjs`.

## Word boundaries

Keep Whole words and Match case optional in [Find](FIND.md#narrow-the-results). Filter before counting and paging. Preserve raw UTF-16 selections after normalization. Check Arabic marks, distinctive Jawi letters, Malay reduplication, compound apostrophes and Indonesian capitals with `browser/word-matches.spec.cjs`.

## Link integrity

Check both actual archives after packaging. Resolve a printed row from the saved page, including joined-page aliases and omitted ranges. Compare each unique reference and its return against the saved note, including accessible labels. Keep unmatched or repeated references unlinked. See [export checks](EXPORT_CHECKS.md) and `test_reading_links.py`.

## Shared introductions and conclusions

For [two articles](COLUMNS.md#shared-introductions-and-conclusions), establish the shared vertical range and whitespace before separating a full-width introduction or closing paragraph. A large heading in one article does not start a chapter by size alone. Preserve explicit chapter signals. Run `test_column_edges.py` and both checks in `browser/column-sections.spec.cjs`.

## Disputed second readings

Keep the additional Arabic vote separate from import and from missing final hamza recovery. Withhold misleading proposals only with strong support for the saved reading. Never silently change a number, name or Jawi word. Preserve real corrections and check both-wrong controls in `test_line_review_disputes.py`.

## Overlapping source ranges

In the reader, prefer an explicit block ID, then a block that starts on the requested page, then a paragraph spanning that page. Check the chapter and the block independently. Preserve the contents return and both halves of split art. Run `browser/shared-destination.spec.cjs`, `browser/spreads.spec.cjs` and `browser/contents.spec.cjs`.

## Source marker ownership

A working link can lead to the wrong paragraph. Validate ordered source labels, destinations and first-block ownership against saved content in both books. Account for the optional generated heading, cover, first split half, fixed sheets and joined labels. Exercise the shifted marker in `test_source_destinations.py`.

## Three parallel articles

Check for [three distinct columns](COLUMNS.md#three-parallel-articles) before accepting a partial two-column layout. Verify both gutters, substantial overlapping prose and the original lines exactly once. Keep uncertain sheets. Test `test_three_columns.py` and `browser/column-sections.spec.cjs`.

## Mixed scripts

Keep [per-passage direction and font checks](MIXED_SCRIPTS.md) separate from book language and page turns. Require reliable native glyph order, disjoint rows and shared horizontal space for [mixed-script extraction](MIXED_PROSE.md). Test with the source, saved runs, both downloads and [reader](../tests/browser/mixed-reader.spec.cjs). Preserve ambiguous pages.

## Chapter destinations and split spreads

Retain [chapter and document comparisons](EXPORT_CHECKS.md) in both formats, including reused covers and repeated titles. In [File preview](FILE_PREVIEW.md) pass the visible physical side from the reader, even after reload. Page-only requests open the first sheet. A direct screen wins. Never derive the second half from PDF number plus one. Run test_spreads.py, test_screens.py, test_chapter_navigation.py and the spreads and file-preview browser tests.

## Ruled newspaper pages

Retain the strict [printing-rule limits](COLUMNS.md#thin-printing-rules). Confirm the two articles independently, then verify the drawing. Keep doubtful graphics and numbered captions. Run test_column_rules.py and the column-sections browser tests.

## Credits and package checks

Keep [title-page evidence](MULTILINGUAL_CREDITS.md) separate from a publisher, role, connective phrase or low-confidence bare name. Preserve embedded choices, page references and user edits. Verify both [package records](EXPORT_CHECKS.md) independently, including explicitly changed roles and directions. Cover tests/test_multilingual_credits.py, tests/test_package_details.py and the multilingual-credits and metadata-scan browser suites.

## Wrapped bilingual text

Retain the [wrap checks](MIXED_PROSE.md) on top of native glyph verification. Do not loosen the gap between scripts to recover line wraps. Include the shuffled and three-line cases in test_mixed_wrapping.py and the wrapped fixture in mixed-reader.spec.cjs.

## Exact Arabic mark comparisons

Keep the default search broad. In [Find](FIND.md#check-a-hamza-or-vowel), optional marks matching preserves combining marks while treating canonical variants alike. Pass the same folding options to range mapping. Test the original selection, trailing vowel, emoji, OCR context and default reset with find-in-book and find-ocr browser tests.

## Emphasis in exported files

Keep style verification per occurrence using [inline style checks](../tests/test_inline_styles.py). KEPUB may split a sentence across several position spans. Retain nested emphasis and superscripts. Ignore stale runs when saved text no longer agrees. Compare the two occurrences of west in the printed-lines browser test.

## Reading structure

Keep [block semantics](../tests/test_block_semantics.py) separate from literal text matching. Check heading level, lists, notes, quotations and inherited direction for the current writer, including KEPUB wrappers and mixed-script page labels. A structurally valid archive can still display a paragraph backwards.

## Simulated screen turns

Use the same page-turn preference as the main reader. Keep arrow handling within the open dialog, leave form controls alone, preserve direction-independent Page Up and Page Down, and check the reader stays put after Escape. Exercise spreads.spec.cjs and file-preview.spec.cjs.

## Position after changing file layout

Preserve [file positions](FILE_PREVIEW.md#reading-positions) after a saved-file turn. Keep a section count from the end to allow the leading KEPUB sheet. A position is local to the dialog and current edition. Use the original PDF destination until the reader navigates. Check both directions of format conversion and a full round trip in test_screens.py and file-preview.spec.cjs.

## Confirm entire compounds

Keep [line-wrap evidence](WORD_WRAPS.md) local to the publication. A smaller hyphenated fragment cannot authorize a longer word. Preserve run boundaries and source spans. Run test_long_compounds.py, test_word_wraps.py, test_wrap_boundaries.py and the printed-lines browser cases.

## Arabic and Jawi credits

Preserve [printed byline evidence](RTL_CREDITS.md), distinguish translator or other works from the author, require a usable Unicode map and keep labels in the book. Rerun test_rtl_credits.py, test_multilingual_credits.py and the four multilingual-credits browser cases.

## Alternating print margins

Keep the [numbered margin checks](MARGINS.md) gated by font, location and consistent folios. Retain linked labels, real years, uncertain positions and disabled cleanup. Protect the five joined sentences as well as the direct starts in test_numbered_margins.py and printed-lines.spec.cjs.

## Fixed-layout guard

Match viewport width and height to the actual image header on every page, even when the same image occurs twice. Cache dimensions per asset and respect cover offsets. Test package and spine overrides in test_illustration_layout.py alongside test_illustrated_editions.py and spreads.spec.cjs.

## Focused comparison

Use [review positions](CHANGED_BLOCKS.md) only to show the parts worth checking. Never post those hints as instructions. Retain strict equal-length comparisons. For split or joined passages, trim matching ends and suppress only unique interior pairs with identical content, source, styles and bytes, crossed by no other shared text. Count both sides independently. Preserve selection while stepping between changes. Include byte changes, generated IDs and large repeated inputs in test_change_ranges.py. Keep selection off when changing the display filter.

## Partial page replacements

Use the [paragraph eligibility rules](KEEP_PARAGRAPHS.md) on both proposal and apply. Never infer consent from the focus filter or submit edited text from the comparison dialog. Recompute eligibility from the staged file, saved book and warnings. Preserve IDs and verified styles on kept rows, fail closed on uncertain or repeated rows, and verify both new downloads and exact undo. Run test_keep_paragraphs.py and preview-changes.spec.cjs.

## Given names and nested jumps

Protect explicit roles when a person's name begins with Oleh. Retain the ambiguous unmarked Malay and Indonesian examples in test_credit_ambiguity.py. Offer [both readings](BYLINE_CHOICES.md) only for ambiguous credits and keep an explicit author label, editor or compiler intact. Verify user choices in the library, portable copy and both creator records. For [nested navigation](FILE_PREVIEW.md#returning-through-linked-screens), pop a link that leads straight back, keep the prior jump and clear stale history after a layout change. Exercise both file-preview.spec.cjs return paths.

## Older draft corrections in comparison panes

Treat the saved text as authoritative when legacy spans no longer reproduce it. Show both changed image descriptions, including an empty proposed description. Keep the narrow-screen comparison regression in preview-changes.spec.cjs. Never hide an edit behind stale formatting or a visually identical thumbnail.

## Offline reading examples

Use [the reading gallery](READING_PROOFS.md) for the second set of release examples. Set the data directory before any backend or fixture import. Keep the original eight stories and linked note separate for historical comparisons. Test the gallery offline from disk and keep personal files, generated ebooks and device observations out of source control. A rendered example does not certify physical hardware.

## Plain numbered notes

For [plain markers](PLAIN_NOTES.md), require an aligned, detached band of smaller native text and matching superscripts in order. Require an aligned separator stroke for a lone plain number. Ambiguous exponents, unmatched rows or a distant caption must not become a single linked note. Test plain and mixed markers in test_plain_notes.py and follow the second note in printed-lines.spec.cjs.

## Repeated corrections

Keep [corrections](CORRECTIONS.md) separate from normalized search. Never edit by a folded search offset. Require literal whole phrases inside one safe run, render the proposed replacement and use only checked hits on the visible results page. A changed replacement clears the selection. Refuse stale ranges and oversized edits. Keep undo scoped to the current draft. Run corrections.spec.cjs, find-in-book.spec.cjs, find-ocr.spec.cjs and word-matches.spec.cjs.

## Short phrases in a different script

Detect Arabic script anywhere in reflowable text. Keep Latin-first paragraphs left to right. Scope the Naskh face to inline Arabic and Jawi without swallowing Latin punctuation, linked numbers or emphasis. A local font can mask missing packaging. Check the archived font and stylesheet in test_inline_naskh.py and the actual painted faces in mixed-reader.spec.cjs. Recompare the original screen kit.

## Reading notes

Keep the [notebook](NOTEBOOK.md) in a separate per-project file across rebuild and undo. Never put entries into the ordinary publication, reading position, backup, logs or library list. Derive page spans and spread side on the server. Validate UTF-16 offsets and both versions. Prefer the original unchanged block before testing for a unique match in the same span. Keep unlinked entries readable. Run test_notebook.py and browser/notebook.spec.cjs, including an RTL spread.

## Reading notebook files

Keep notebook files separate from ordinary exports. Snapshot the saved entries with both versions under the lock. Release the lock before calling the standard export pipeline in a temporary directory. Preserve source attribution without crediting the source author for private notes. Check ebook contents, chapter navigation, mixed-script font, page ranges and cleanup on failure in test_notebook_export.py, test_notebook.py and the real browser downloads.

## Focus mode and footer clearance

Keep the [reader](FOCUS.md) mounted across focus changes. Isolate the studio without locking its notebook dialog. Escape should dismiss only the top layer. Preserve exact character offsets and spread identity. Check the visible footer within the display as well as the browser viewport. A 30 px grid track once cropped 8 px from illustrated footers. See focus-reading.spec.cjs.

## Numbers inside notes

Treat a bare number as a [hanging continuation](PLAIN_NOTES.md#dates-and-measurements-on-the-next-line) only with an unfinished line and reliable geometry. A fresh matching reference, a dot, closing parenthesis or aligned marker rules it out. Preserve detached numbered captions with separate position evidence. Keep the date, distance, caption and negative tests in test_plain_notes.py.

## Note-heavy pages

Keep the [local type-size recovery](PLAIN_NOTES.md#when-the-notes-outweigh-the-main-text) after ordinary note detection. Require a single short dividing rule, a detached band and three aligned regular prose lines, two with distinct matching references and one without. Recheck the whole band in order. Do not retune the rest of the document, use OCR glyphs as native evidence or absorb a nearby numbered caption. Keep [negative cases](../tests/test_plain_notes.py) and [browser return paths](../tests/browser/printed-lines.spec.cjs) with changes to page roles.

## Reading notebook typography

Set the notebook publication type only on the temporary export. In [the first selected chapter](../backend/notebook_export.py) print the title once if it already matches the heading after normalizing spaces. Keep the author, translator or editor credit. Preserve structured quotation markup and set its rule by the direction of each paragraph. Check [both formats](../tests/test_notebook_export.py) and keep this CSS out of ordinary books.

## Reading examples

Keep the [gallery](READING_PROOFS.md) reproducible with original examples, the normal API, the real EPUB and KEPUB downloads and a separate temporary library. Compare the complete mixed-script page to its selected notebook passages. Keep checks for quotation boundaries, omissions, author credits, note returns, EPUBCheck errors and warnings, and offline reading on narrow screens. Never use a private project or real notes for screenshots.

## Unsaved notes and browser navigation

Check the [notebook](NOTEBOOK.md) before a same-document route opens another book or the library. Browser unload protection alone cannot cover fragment changes. Keep the draft, focus and current address when the user cancels or a write is in progress. After an explicit discard, the library must scroll even when the notebook and Focus mode close together. Retain both address tests in [the browser suite](../tests/browser/notebook.spec.cjs).

## Styled note returns

Keep the numeric link on the leading digits in the source text, even if the formatted XHTML starts with emphasis or a Naskh span. Preserve the direction of the original paragraph, discard stale styling, retain punctuation and keep the generated arrow for notes without a separate leading number. Verify actual link text and labels as well as the href and return destination in [both formats](../tests/test_plain_notes.py). In the original linked note fixture the first number is bold.
