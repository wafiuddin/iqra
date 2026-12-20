# How Iqra was tested

The [iteration log](ITERATIONS.md) records follow-up fixes and measurements. Earlier results below describe the fixtures and conditions used at the time. See [OCR line review](OCR_REVIEW.md) for the corrected skewed Jawi paragraph.

The checks cover the exported files, the extracted content, and the browser preview. EPUBCheck can catch an invalid ebook while missing a misread name or a misplaced paragraph. Compare a few representative pages before relying on an export.

## Iteration 46 checks

All conversions used generated PDFs and an isolated library. A Jawi book, a comic, a manga and a text story went through the normal PDF import flow with both ebook formats selected.

| Check | Result |
| --- | --- |
| Folder copies | All eight saved files matched their corresponding downloads byte for byte and passed EPUBCheck. |
| Reading order | Saved blocks were checked against the source. All 143 rendered screen pairs matched between the EPUB and KEPUB across eight viewport sizes. |
| Restart | The chosen folder and collection survived a server restart. Saving the same file again produced no duplicate. |
| Responsive layout | Full shelf, compact converter and list view passed 66 layout checks across 22 widths from 320 to 1440 pixels. |
| Regression tests | 122 distinct Python tests and 50 distinct browser tests passed across targeted runs. These include disconnected folder recovery, stale settings, reading positions, right-to-left navigation, batch import and export quality. |

The macOS chooser script compiled. Tests simulated selection, cancellation and timeout. The native dialog, a physical removable drive and a hardware e-reader still need hands-on checks. The [library guide](READING_LIBRARY.md) explains what stays in the project and which preferences are specific to one browser.

## Iteration 45 checks

Each [export quality](EXPORT_QUALITY.md) was tested on the eight generated stories and the linked footnote fixture in a temporary library. The same saved chapters and PDF were used across all presets for each book. All 54 downloads passed EPUBCheck with zero warnings. The stories had no extra or missing paragraph breaks. The footnote and return links survived in both formats.

| Preset | Nine EPUBs in bytes | Nine KEPUBs in bytes | Total saving | Screens identical to iteration 44 |
| --- | ---: | ---: | ---: | ---: |
| Original quality | 5,446,336 | 5,453,096 | Baseline | 640 of 640 |
| Balanced | 4,476,961 | 4,483,722 | 17.8% | 544 of 640 |
| Compact | 2,962,830 | 2,969,589 | 45.6% | 400 of 640 |

The 96 changed Balanced screens were comic and manga body pages. Compact changed the same 96 screens and 144 cover screens. All 400 text screens matched at every preset. XHTML and styles matched the previous kit, all 320 reflowable source destinations matched per preset and EPUB and KEPUB rendered alike at eight display sizes. The story covers and illustrated sheets passed the 3 by 4 tile comparison with the source PDF. The local comparison ZIP contains nine PDFs, 54 ebooks, measured sizes and a reading guide. All 65 files were read back.

With both Balanced downloads available, the other sizes were estimated within one byte on this small set. These fixtures fit within the image sample limit. Larger books can differ appreciably. A separate 1,500-image test checks the sampling bound. Readability on physical displays remains [open for testing](DEVICE_CHECKS.md).

The first scan runs found 40 failures in four column suites because JPEG recompression touched sparse print. The Balanced guard fixed these cases without dropping the byte comparisons. The full and focused runs together cover all 1,487 collected Python cases in 95 files with scan matrices enabled. The three follow-up groups passed 90, 71 and 43 tests, including repeats. All 14 illustrated-edition checks also passed with the generated PDF cover explicitly selected. Existing SWIG deprecation warnings remain.

All 22 focused Chrome cases passed. Twelve were repeated after the final estimate changes, including the real Jawi export, 320-pixel view and unavailable sizes. Two production builds matched, 66 palette checks passed and all 13 served files matched the tested build. Existing project file identities, sizes and modification times were unchanged after restarting Iqra.

## Iteration 44 checks

| Check | Outcome |
| --- | --- |
| Python with scan matrices enabled | 1,441 passed across 90 files in four disjoint groups of 338, 385, 403 and 315. The final styled-number change passed 196 focused cases including six new ones. This accounts for all 1,447 collected cases across the runs. No skips. Existing SWIG deprecation warnings remain. |
| Chrome with generated books | All 118 collected cases in 43 files passed across the runs. Each was matched by file and test name. Two subsequent groups of 11 and 10 covered the final notebook, focus, preview and printed-note behavior. Repeat passes count once. |
| Production interface | Two byte-identical builds. All 66 palette checks passed. The local server exposed the notebook routes and served all 13 tested files unchanged. |
| [Device kit](DEVICE_CHECKS.md) | All 18 downloads for the eight original stories and linked note passed EPUBCheck without warnings. No added or lost paragraph breaks were reported. All 320 reflowable source destinations resolved. |
| [Offline gallery](READING_PROOFS.md) | Ten original PDFs, 11 comparisons and 22 more EPUBCheck-clean downloads. Chrome checked 101 screen views, both formats and the layout at 320 and 1250 pixels. There were no external requests. |
| [Physical devices](DEVICE_CHECKS.md) | 76 checks prepared. All remain untested. |

### Reading the differences

Compared with iteration 30, **624 of 640** grayscale screens matched exactly. The comparison command reported differences and exited nonzero. Every difference was on screen 2 of *The Lighthouse Postcard*, one for each of eight sizes in two formats. The bold **1** now returns to the source instead of an extra arrow in front of it. For all 16 comparisons the body pixels above the note, the chapter markup outside its aside, the visible text after removing the old arrow, and both resolved link positions matched. Both kits were kept. No tolerance was added to the comparison.

One initial phone preview test failed because two browser runs shared a temporary shelf. A separate run changed the list of project IDs during the check. An isolated run with the unchanged assertion passed. Run a single browser worker per temporary library. Use the documented local test port for writes.

The examples use generated content. The [note examples](PLAIN_NOTES.md) test native text and deliberate ambiguities. They cannot predict every scan, handwriting style, unusual font map or multicolumn page. Existing personal projects were excluded from the conversions. Their file identities, sizes and modification times matched before and after verification.

## Iteration 30 checks

| Check | Outcome |
| --- | --- |
| All Python tests with scan matrices enabled | 1,334 passed across 86 files. The three disjoint runs passed 638, 406 and 290 tests. No skips. The bindings printed SWIG deprecation warnings. |
| Chrome in an isolated library | 101 passed in two groups of 52 and 49. Eight of those tests passed again in a fresh library, covering multilingual credits and conversion changes. |
| Build and color palette | Two byte-identical production builds. All 66 palette checks passed. |
| Original eight stories and the linked note | 18 actual downloads passed EPUBCheck with zero errors and warnings. Both formats matched the saved content. |
| Iteration 9 compared with iteration 30 | All 27 input and output files in the baseline matched the saved edition 9 kit. All 640 grayscale screen comparisons matched and 320 of 320 source links resolved in the new files. |
| [Additional reading proofs](READING_PROOFS.md) | Nine generated PDFs, 18 more EPUBCheck-clean downloads, 91 offline screen views at two browser widths and no external requests. |
| [Physical devices](DEVICE_CHECKS.md) | 76 prepared checks. All untested. |

The original kit checks established behavior. The new examples let you inspect changes such as a paragraph continuing across a footer, an Arabic passage inside Latin text and a title page after a publisher credit. The two kits use separate inputs. Deliberately altered files in [export tests](EXPORT_CHECKS.md) measure whether the checker catches errors that can survive structural validation.

Keep OCR and reading-order claims specific to the evidence. An unlabelled *Oleh* in an untagged PDF can be a given name or a byline. Close-set bilingual text may still require a page image. Physical-device fonts, layout and note behavior remain unverified.

## Iteration 9 results

| Check | Outcome |
| --- | --- |
| Python tests with scan matrices | 698 passed across the full suite and the new comparison tests |
| Browser tests in an isolated library | 70 passed with one Chrome worker |
| Production build and color checks | Two matching builds and 66 passing contrast checks |
| Eight stories and a linked note | 18 files passed EPUBCheck without warnings and matched saved content |
| Cycle 2 compared with cycle 9 | 640 identical grayscale screens and all 320 reflowable source links resolved |
| Physical e-reader | 76 checks prepared, all untested |

See [the release record](ITERATIONS.md#iteration-9) for timing conditions and remaining work. [OCR accuracy](OCR_REVIEW.md#earlier-difficult-pages) is tracked separately. A passing test can document a remaining recognition error.

## Run the checks

After [setup](../README.md#quick-start), run these commands from the repository root.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR IQRA_SCAN_MATRIX=1 .venv/bin/python -m pytest -q -rs tests
npm --prefix frontend run build
node frontend/scripts/audit-palette.mjs
```

Follow [Browser tests in a separate library](AI_CONTEXT.md#browser-tests-in-a-separate-library) to isolate test projects. Playwright uses the macOS installation of Google Chrome when available or its own Chromium build. Missing OCR data, kepubify, or EPUBCheck can cause the corresponding Python tests to skip. Check the test summary.

### Compare two releases

Keep the [sample kit](DEVICE_CHECKS.md) generated before changing conversion code. Make a second kit after the change. Run from the repository root with the same Python environment for both renders.

```sh
checks="$(mktemp -d)"
.venv/bin/python scripts/check_samples.py --save-to "$checks/before"
# After making the change, in the same shell
.venv/bin/python scripts/check_samples.py --save-to "$checks/after"
.venv/bin/python -m scripts.compare_samples "$checks/before" "$checks/after"
```

The [comparison](../scripts/compare_samples.py) renders both sets of 18 books at eight sizes. A shared error in EPUB and KEPUB can escape a comparison between formats. This check compares each file with its previous version. It reports changed, added or missing grayscale screens and any difference in the source labels or their destinations. Screen numbers start at one. Zero means a link did not resolve. Graphic books use the destination sheet. The summary counts reflowable links separately.

The command exits with a nonzero status on differences or unresolved destinations. Inspect each change against the PDF before accepting a new reference kit. MuPDF versions and fonts can affect the pixels. Identical screens cannot establish OCR accuracy or how a specific e-reader will display the book.

## Built-in sample books

Use **Samples → Arabic & Jawi** or **Comics & manga**. The four original example PDFs have a cover and three interior sheets each. The comparisons use Automatic mode with local OCR, EPUBCheck and kepubify installed. They exercise the same conversion path as an import.

| Source | Observed result in the current conversion |
| --- | --- |
| Arabic · بستان الغيوم | 243 editable words, including headings. All 3 headings and 12 paragraphs matched the authored text in the saved book and both exports. |
| Malay Jawi · ڤراهو کچيل ميرا | 188 editable words, including headings. All 3 headings and 12 paragraphs matched, including the distinctive Jawi letters. |
| Color comic · Bolt and the Last Star | Four intact sheets in left-to-right order. All dialogue stayed inside its panels. |
| Monochrome manga · The Paper Crane | Four intact sheets in right-to-left reading order. The English dialogue and the PDF’s physical page sequence stayed unchanged. |

The searchable stories used no OCR. Their first pages remained images and the body text reflowed. The graphics had no OCR pass over speech bubbles. Each illustrated sheet was checked against the PDF in 12 regions with mean absolute difference under 5 per RGB channel on a 0–255 scale. For each of the four books, EPUB and KEPUB produced identical grayscale screens in MuPDF at 320 × 700, 600 × 800, 720 × 480 and 758 × 1024. The tests also measure page bounds, horizontal centering and proportions. Some engines leave extra white space below the art on tall screens.

The four new PDFs were opened in Chrome with the PDF beside the reader, then checked at phone width. Simulated swipes advanced all four books. Zoom opened the comic at the left edge and the manga at the right edge.

The first cover check at 758 × 1024 exposed a blank opening screen even though EPUBCheck passed. After isolating cover styles from text spacing, all eight built-in books, including the four earlier English stories, opened with a complete cover in both formats. The cover check used the four sizes above plus 360 × 740, 480 × 640, 1072 × 1448 and 1264 × 1680. All 16 downloads passed EPUBCheck without errors or warnings. No physical e-reader was used. Reader firmware can apply different margins and typography.

### OCR comparison on flattened copies

Each story was rendered at 200 dpi in grayscale and placed in a PDF with its original metadata and bookmarks but no selectable text. Automatic recognition recovered one heading and four paragraphs on each interior page. The percentages below are character sequence similarities between each printed chapter and the joined output, computed by `difflib.SequenceMatcher` with `autojunk=False`. These figures describe these pages only.

| Text | Page 2 | Page 3 | Page 4 |
| --- | ---: | ---: | ---: |
| Arabic | 98.45% | 98.87% | 99.33% |
| Jawi | 98.74% | 98.82% | 97.81% |

On the second Arabic chapter, repeated recognition of غ as ڠ previously selected the wrong model and produced 95.38% similarity. The revised selection checks competing evidence across the page. Punctuation and dotted letters still need review. These four additional exports passed EPUBCheck and retained the recognized paragraphs. See `tests/test_demo_rtl.py` and `tests/test_illustrated_editions.py` for reproducible checks.

## Printed Arabic and Malay Jawi

The fixtures in `tests/test_rtl_ocr.py` render original text to pixels and place the images in PDFs with no selectable text. Each scan runs with Automatic and with its specific language selected. Separate title pages follow two blank pages and check that Iqra finds an explicit author credit in the scan.

| Check | Observed result |
| --- | --- |
| Short Arabic scan | All 29 words in order, including the year 2025 |
| Short Jawi scan | All 28 words in order, including چ, ڤ, ڠ, ݢ and ڽ |
| Automatic import | Editable paragraphs and the expected `ar` or `ms-Arab` tag for each scan |
| Preview and editing | All four paragraphs on each scan matched the saved text and read right to left |
| Both ebook formats | The four downloads retained the words in order, carried RTL page progression and passed EPUBCheck without warnings |
| Reader navigation | Desktop and mobile tests cover mirrored controls, swipes, keyboard navigation, mixed Latin runs, footnote returns and contents jumps |

Longer three-paragraph scans in two typefaces kept their paragraph boundaries, with some letter and word-spacing errors. These clean, synthetic pages provide regression checks. They cannot predict accuracy on a different book, a handwritten page or a damaged scan.

## Searchable scans with reading errors

Run `.venv/bin/python -m pytest -q tests/test_scan_text.py tests/test_scan_metadata.py tests/test_scan_chapters.py tests/test_scan_margins.py`. Synthetic books exercise invisible text, clean and visible alternatives, page-ID bookmarks, right-aligned credits, damaged folios, paragraph and dialogue breaks, asterisk notes and ambiguous recognition. The archive checks cover EPUB and, when kepubify is installed, KEPUB.

For a new scan, work on a separate local import. Compare the suggested title and credit against the printed title page. Check the first and last words around a photograph, a footnote, a chapter boundary and a change in page dimensions. Match every printed contents link to its destination heading, follow both directions of note links and verify the images in both files. Check every omitted sheet at full resolution and retain the PDF for review.

In a local comparison, Chrome followed all 15 printed destinations and both footnotes and returned to the reading position at 375 px and 1320 px. Both downloads passed EPUBCheck without warnings. Their text, links and retained illustrations matched the saved edition. The original project and source PDF remained byte-for-byte unchanged. These checks confirm navigation and export fidelity. OCR can still misread individual words and punctuation.

## Illustrated book

The reference PDF was the [77-page edition of *Alice’s Adventures in Wonderland* by Lewis Carroll, illustrated by John Tenniel](https://commons.wikimedia.org/wiki/File:Alice%27s_Adventures_In_Wonderland_(IA_AlicesAdventuresInWonderland).pdf). The PDF has a searchable text layer. Its SHA-256 digest was `73fc3e86cd5f037c69eddf675f6bec923c5a029db78f7da977f025ea8471beaf`.

The test used automatic conversion, English OCR when needed, header removal, dehyphenation, chapter detection, and image extraction. The full book was selected with the first page as the cover. The tools were PyMuPDF 1.26.5, kepubify 4.0.4, and EPUBCheck 5.4.0.

| Check | Observed result |
| --- | --- |
| Source coverage | All 77 pages represented, with 59 reflowed and 18 preserved as page images |
| Navigation | 14 sections, including all 12 story chapters |
| Illustrations | 32 separate image blocks and 10 more image placements within preserved pages |
| Text retention | All 21,653 normalized tokens from reflowed pages in source order |
| EPUBCheck | Zero errors and zero warnings for both downloads |
| KEPUB conversion | 2,112 reading position spans and the same chapter text as the EPUB after whitespace normalization |
| Independent rendering | MuPDF opened both files and produced 143 screens at 480 × 640 points and a font size of 14 |

The text comparison omitted the preserved pages and 101 running header or page number lines at measured positions. Both streams used Unicode NFKC normalization, lowercasing, joined line-end hyphens, and alphanumeric tokenization. The comparison checks words and their order. It does not check punctuation or paragraph boundaries. On page 5, for example, prose wrapped around an illustration split into two paragraphs.

An optional live cover search for the same title returned eight Open Library suggestions. The selected image from [Open Library work OL138052W](https://openlibrary.org/works/OL138052W) appeared in both exports. Availability and edition matches can change.

## Automatic page checks

`tests/test_quality.py` deliberately removes and duplicates lines, changes a number, empties a middle sheet between two halves of a sentence and returns no OCR text for unmapped glyphs. The tests check that Iqra keeps complete editable text when available and restores the source image when necessary. Other fixtures test a sparse display sheet, combining marks, ligatures and explicit page omissions.

After the recovery changes, `scripts/check_samples.py` validated all 16 exports from the eight built-in books. The two formats matched on 304 rendered screens across eight sizes. No paragraph breaks were added or lost.

In a separate local check of two long books, all 60 printed contents links opened their destinations in Chrome at 375 px and 1360 px. Both linked notes supported return navigation. The reader showed numbered artwork above a single heading. Every selected sheet was represented in the saved book or recorded as omitted. The original PDFs and saved projects were unchanged.

All four downloads passed EPUBCheck. Each format contained the 2,840 saved text blocks across the two books after Unicode and whitespace normalization. Retained interior images matched the saved assets and internal chapter links resolved. Four flagged passages in the scan were corrected by hand against the PDF before the final export. These checks measure export fidelity. Individual OCR errors and unlinked references can remain.

## Regression coverage

- **Book details.** Synthetic PDFs put the title and byline on later pages, including page 12. Tests also cover wrapped subtitles, absent author evidence, editor and compiler credits, scanned pages and preservation of manual edits.
- **Structure.** Fixtures check wrapped contents entries, PDF destinations, missing targets, printed page labels, index indentation, publisher artwork, and OCR review notes.
- **Conversion progress.** `tests/browser/conversion.spec.cjs` follows a synthetic job from queue to reader. It measures the page throughout the turn, pauses the animation while progress changes and checks that the illustration and status remain usable if the player fails to load. A 320 px viewport exercises a long title and live changes to reduced motion.
- **Covers.** Tests use controlled catalog responses, local uploads, and real ebook packaging. They verify that the chosen image survives reprocessing and reaches both files.
- **Reader.** Browser checks cover keyboard and touch navigation, footnote jumps and returns, saved position, visible focus, text resizing, narrow screens and reduced motion. The built-in story, *The Moonlight Post Office*, provides a complete example without requiring a personal PDF.
- **Contrast.** The [palette report](../frontend/palette-audit.json) checks 55 color combinations across the app and three reading themes. Observed minimum contrast was 4.593:1 for normal interface text, 3.082:1 for control boundaries, and 9.748:1 for reading text.

## Milestone checks

On 20 December 2026 the production frontend built successfully. All 359 Python tests passed with `IQRA_SCAN_MATRIX=1`, including the opt-in scan matrix. The five warnings were deprecation notices from PyMuPDF's SWIG bindings. Chrome passed all 45 Playwright tests against a separate local library. All 66 color contrast checks passed.

The final [sample check](../scripts/check_samples.py) converted 33 source pages across eight books. All 16 exports passed EPUBCheck with zero errors and warnings. There were 304 matching grayscale screen pairs across eight sizes, with no extra or missing authored paragraph breaks. Generating, converting and validating the samples took 60.7 seconds in one run with other tests running. Peak child process RSS was 407.0 MiB. Rendering time and the separate linked-note fixture are excluded from the conversion time. The ninth fixture also passed in both formats.

The automated checks required zero manual corrections to complete. They cannot establish the number of edits a human proofreader would make per 100 pages. Keep timing and human editorial effort separate.

**Page review** — Chrome reached all 35 source pages in a selected range with overlapping notes, including the final page. The 320 px layout, undo, resume and revision reset passed. Review issued no writes.

**Small text corrections** — A synthetic PDF containing two linked notes retained bold, italic and both return links after a spelling correction. Removing one marker kept both notes legible and only the other link pair in EPUB and KEPUB.

**Rebuild recovery** — A failed rebuild left the edited Jawi example intact. Undo recovered its split chapter, settings, cover and both downloads byte for byte. In Chrome, cancel kept a draft and undo after reload returned to the saved position with the corrected text. An unexported edit returned with no stale downloads.

**Sample and device checks** — The initial eight-sample run matched 305 EPUB and KEPUB page pairs across eight grayscale screen sizes. It identified nine extra paragraph breaks in the English stories. No physical e-reader was connected.

**Illustrated prose** — All four English examples now match the authored paragraph breaks, down from nine extra breaks. All 16 exports passed, with 304 matching screen pairs. A synthetic case based on the earlier page 5 observation kept the italic phrase, artwork and final paragraph separate at 1440 and 390 px in Chrome. The private reference was not retested.

**Retry a PDF page** — A real range import kept the corrections on pages 11 and 13 while page 12 changed to an image in both exports. A stale preview failed safely. Chrome checked an English OCR preview, cancellation, a page replacement and undo. The full source sheet and proposed image fit their preview panes at both 350 and 1240 px.

**Printed contents links** — Across 13 synthetic books and 48 printed entries, 19 recovered links matched the expected destination, 28 rows remained unlinked and one explicit link pointed outside the selected range and stayed inactive. No incorrect link appeared in this set. In an additional browser fixture, the labels v, 1 and 3 reached PDF pages 2, 3 and 5. The fourth row stayed inactive. Chrome checked jumps and returns at desktop and phone widths.

**Difficult scans** — The 25-page synthetic scan matrix recovered editable text on all pages. The 350 px browser test checked six paragraphs from a sideways scan, the source bytes, both downloads and the last word above the footer at enlarged text.

**Comic and manga spreads** — An automatic landscape book and a rotated RTL fixture kept three source pages. Confirming the split produced four reading screens. Both halves matched every decoded pixel of the corresponding JPEG crop. The EPUB and KEPUB spines had the expected image order and dimensions. Chrome verified zoom, both directions, reload on the second half, and undo.

**Multi-book import** — A mixed test with a novel, image-only scan, illustrated book, damaged PDF and rejected upload passed in 25.75 seconds with peak child RSS of 417.6 MiB on macOS. This short run included validation and used OCR off to check image preservation. It does not predict the cost of long scans. Chrome at 360 px verified cancellation, reload, retry and earlier download integrity. Separate checks covered pause, resume and dismissal without deleting any saved book.

### Rotated, skewed and faded scans

Run `IQRA_SCAN_MATRIX=1 .venv/bin/python -m pytest -q -s tests/test_scan_cleanup.py -k automatic_matrix` with all five local readers installed. Each language has six newly written sentences rendered in five ways, clockwise, counterclockwise, upside down, skewed by five degrees and faded. The first result is the initial OCR pass. Final error counts compare saved prose to the original including punctuation and spaces. Timings cover extraction with known metadata, including model startup, excluding document generation and export.

| Language | First pass errors | Final character errors | Extraction |
| --- | ---: | ---: | ---: |
| English | 52.89% | 10 / 1,490 | 5.30 s |
| Malay | 67.57% | 0 / 1,335 | 5.33 s |
| Indonesian | 55.93% | 6 / 1,400 | 5.56 s |
| Arabic | 94.31% | 0 / 1,055 | 12.52 s |
| Malay Jawi | 88.30% | 0 / 855 | 8.29 s |

In this set 16 character errors remained out of 6,135 characters. One skewed Jawi page joined two paragraphs, leaving 124 of 125 expected boundaries and no extra breaks. These short, controlled pages do not establish accuracy on other typefaces, handwriting, or damaged originals.

## Limits

These checks ran on a computer. Physical e-reader firmware, every language, vertical writing, and all scan or page layouts remain unverified. Preserved page images retain their layout but do not support text resizing or dictionary lookup. Review complex tables, poetry, footnotes, and OCR output with the original PDF.
