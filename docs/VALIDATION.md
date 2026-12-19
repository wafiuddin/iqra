# How Iqra was tested

The checks cover the exported files, the extracted content, and the browser preview. EPUBCheck can catch an invalid ebook while missing a misread name or a misplaced paragraph. Compare a few representative pages before relying on an export.

## Run the checks

After [setup](../README.md#quick-start), run these commands from the repository root.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR .venv/bin/python -m pytest -q -rs tests
npm --prefix frontend run build
node frontend/scripts/audit-palette.mjs
```

Follow [Browser tests in a separate library](AI_CONTEXT.md#browser-tests-in-a-separate-library) to isolate test projects. Playwright uses the macOS installation of Google Chrome when available or its own Chromium build. Missing OCR data, kepubify, or EPUBCheck can cause the corresponding Python tests to skip. Check the test summary.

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

## Regression coverage

- **Book details.** Synthetic PDFs put the title and byline on later pages, including page 12. Tests also cover wrapped subtitles, absent author evidence, editor and compiler credits, scanned pages and preservation of manual edits.
- **Structure.** Fixtures check wrapped contents entries, PDF destinations, missing targets, printed page labels, index indentation, publisher artwork, and OCR review notes.
- **Covers.** Tests use controlled catalog responses, local uploads, and real ebook packaging. They verify that the chosen image survives reprocessing and reaches both files.
- **Reader.** Browser checks cover keyboard and touch navigation, footnote jumps and returns, saved position, visible focus, text resizing, narrow screens and reduced motion. The built-in story, *The Moonlight Post Office*, provides a complete example without requiring a personal PDF.
- **Contrast.** The [palette report](../frontend/palette-audit.json) checks 55 color combinations across the app and three reading themes. Observed minimum contrast was 4.593:1 for normal interface text, 3.082:1 for control boundaries, and 9.748:1 for reading text.

## Limits

These checks ran on a computer. Physical e-reader firmware, every language, vertical writing, and all scan or page layouts remain unverified. Preserved page images retain their layout but do not support text resizing or dictionary lookup. Review complex tables, poetry, footnotes, and OCR output with the original PDF.
