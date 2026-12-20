# Review a recognized line

In **Reading preview → Compare PDF**, choose a scanned page and select **Check OCR lines**. The panel shows a crop of the print, the saved text and a new reading. Check the crop before choosing **Use new reading**, typing a correction or choosing **Keep saved text**. You can work on multiple lines before you apply them to the draft. **Save** writes the draft. Export again to update the downloads.

Iqra puts likely differences first. It calls out disputed numbers, capitals, possible names, similar letters, Arabic or Jawi dots and vowel marks. Two readings can agree on a wrong word. A warning means the line warrants a closer look. The text stays as saved unless you choose a correction.

## What the checks protect

- A request runs on one local page and checks the saved revision. It leaves the PDF, chapters, downloads and undo point intact. Save existing edits before starting.
- The reader matches complete words to a unique, unchanged passage on the selected sheet. Repeated and overlapping matches, paragraphs with note links, text already changed beyond an exact match, headings and preserved images stay out of line replacement. Use **Edit chapters** or **Retry page** when a line cannot be matched.
- The crop comes from the PDF or the temporary upright scan used during recognition. A second reading comes from a different sampling scale with adjusted contrast, or from a cleanup pass withheld from automatic import. A cleanup pass that disputed a number or name still needs explicit approval.
- The comparison checks at most 180 source rows and displays up to 80 verified crops, prioritizing disagreements. An ambiguous or low-confidence alternative remains unavailable. A line can still be corrected by hand. This feature does not guarantee that every OCR error is identified.
- The editor applies corrections in descending order of their position in the original block. The existing inline editor preserves unrelated runs. The deskewed RTL paragraph guard requires a tighter gap after a complete sentence when the page has no recurring line-spacing evidence. Normal RTL wraps keep the previous spacing rules.

## Reproduce

Run from the repository root with all five local recognition models. Run the browser fixture with an [isolated library](AI_CONTEXT.md#browser-tests-in-a-separate-library).

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR IQRA_SCAN_MATRIX=1 .venv/bin/python -m pytest -q -s tests/test_scan_cleanup.py tests/test_line_review.py tests/test_line_review_matrix.py
IQRA_TEST_URL=http://127.0.0.1:5173 npm --prefix frontend run test:browser -- tests/browser/line-review.spec.cjs
```

### Five additional scan pages

Each independent fixture has four original paragraphs rasterized at 192 dpi. Automatic import received known metadata. Error counts include punctuation, spaces and marks before any manual correction. The comparison runs directly in the test process. Timings exclude test PDF generation, packaging and the extra process launch used by the app. The first Arabic-script page includes model startup.

| Page | Character edits | Extra / missing breaks | Unnecessary images | Import | Review |
| --- | ---: | ---: | ---: | ---: | ---: |
| English | 1 / 190 | 0 / 0 | 0 | 0.17 s | 0.31 s |
| Malay | 0 / 164 | 0 / 0 | 0 | 0.16 s | 0.29 s |
| Indonesian | 1 / 168 | 0 / 0 | 0 | 0.16 s | 0.30 s |
| Arabic | 1 / 120 | 0 / 0 | 0 | 5.47 s | 0.60 s |
| Malay Jawi | 0 / 115 | 0 / 0 | 0 | 0.31 s | 0.58 s |

All 20 printed lines aligned with saved passages. EPUB and KEPUB contained the saved paragraphs in order for all five examples. Three character errors remained in the 757 characters. The retry recovered a missing English space. The Indonesian I/l ambiguity was flagged even though both readings agreed. An Arabic final letter was wrong in both readings and required visual inspection.

### Earlier difficult pages

The original 25-page matrix kept all 125 expected paragraph boundaries, including the previously merged pair on the skewed Jawi sheet. The 16 character errors in 6,135 characters remained after automatic extraction. No page unnecessarily became an image. A separate local review of the affected pages offered the correct readings for all ten character differences on the skewed English page, including the disputed number. On the Indonesian pages a retry corrected one character. Five instances of lowercase l in place of uppercase I persisted in both readings and were flagged for manual comparison. This is evidence from synthetic pages with known originals. It does not predict accuracy or editorial effort on other PDFs.
