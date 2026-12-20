# Compare a conversion with its PDF

Open `index.html` in the extracted gallery folder. Choose an example, then switch between **EPUB** and **KEPUB**. Each panel has its own arrows because one printed page can span several screens. Select a page image for a larger view. The download links point to local files.

These are original test pages. No personal projects or network access are needed. The saved edition panel contains grayscale screenshots from the same renderer as [File preview](FILE_PREVIEW.md), using the large display and larger type. Open the ebook on your [e-reader](DEVICE_CHECKS.md) to try its fonts, links and page turns. The gallery keeps the extra opening screen that the KEPUB converter can insert. Each example opens at the relevant PDF page.

![Original bilingual page and its reflowed EPUB in the comparison gallery](reading-proofs.png)

## What to inspect

| Example | Look for |
| --- | --- |
| [Two scripts, one page](MIXED_PROSE.md) | Six paragraphs in print order. Check the Arabic parentheses and the number following PDF in the Jawi passage. |
| [A reader’s notebook](NOTEBOOK.md#take-your-notebook-with-you) | Return to the first example to compare the full edition. Here the first and fourth passages have comments. Look for the line beside each quotation on its starting side. |
| [Two newspaper columns](COLUMNS.md#thin-printing-rules) | L12 comes before R01. Compare L03 and R04 with the italic print. |
| [Alternating footers](MARGINS.md) | Page 1 ends mid-sentence. Page 2 continues it without picking up the footer. Repeat through page 6. |
| [Emphasis and raised type](EXPORT_CHECKS.md) | Only the first *west* is bold. Italics cross sentence boundaries and the final 1 is raised. |
| [A word across two pages](WORD_WRAPS.md) | Both instances of *state-of-the-art* keep the complete spelling. |
| [Malay and Indonesian title pages](MULTILINGUAL_CREDITS.md) | Check the title and name on page 3. The opening half-title and publisher are excluded from those fields. |
| [Arabic and Jawi title pages](RTL_CREDITS.md) | Compare the inline Arabic credit and stacked Jawi credit with the names above the panes. |
| [Two numbered footnotes](PLAIN_NOTES.md) | Compare the two note numbers and the italic continuation. Download a copy to follow both raised numbers and their return links. |

## Make a fresh gallery

After [setup](../README.md#quick-start) run the following from the repository root. Choose an output folder that does not exist yet.

```sh
mkdir -p .data/qa
.venv/bin/python scripts/check_proof_books.py --save-to .data/qa/reading-proofs
node scripts/check_proof_gallery.cjs .data/qa/reading-proofs
```

[The generator](../scripts/check_proof_books.py) uses a temporary library, the same PDF fixtures as the automated tests and the normal import API. It requests native text with OCR off and no separate cover. It compares the uploaded bytes with the stored PDF, checks text or credits against the example, requires both content comparisons and checks both EPUBCheck reports for zero errors and warnings. For the notebook it also checks the quotations and comments in the actual ebooks, verifies that an unselected paragraph is absent and rereads the unchanged book. Both formats of the footnote example must contain the two destinations and return links. If any check fails, the run stops before writing the gallery index.

The [offline check](../scripts/check_proof_gallery.cjs) uses the same browser installation as the app tests. It checks both formats, each page image, navigation, local links and overflow at 320 and 1250 pixels.

Keep the folder together when copying it. The HTML, SVG logo, PNGs, PDFs and downloads are all local. The 11 comparisons share ten original PDFs and include 22 downloads. All ten sources have selectable text. See [OCR line review](OCR_REVIEW.md) for scan tests.
