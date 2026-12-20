# Review a recognized line

In **Reading preview → Compare PDF**, choose a scanned page and select **Check OCR lines**. The panel shows a crop of the print, the saved text and a new reading. Check the crop before choosing **Use new reading**, typing a correction or choosing **Keep saved text**. You can work on multiple lines before you apply them to the draft. **Save** writes the draft. Export again to update the downloads.

Iqra puts likely differences first. It calls out disputed numbers, capitals, possible names, similar letters, Arabic or Jawi dots and vowel marks. Two readings can agree on a wrong word. A warning means the line warrants a closer look. The text stays as saved unless you choose a correction.

### Check the final hamza

The Arabic reader sometimes reads `ئ` as `ى` at the end of a word. For example, two readings of one sample both returned `الشاطى` where the printed word was `الشاطئ`. If you see **Check the final hamza**, compare the marked word with the scan. Many words, including `على`, correctly end in `ى`.

- Only an explicit line review can request these extra readings. The first two Arabic readings must agree on a uniquely matched saved line. Jawi projects tagged `ms-Arab`, Jawi readings and lines containing letters outside the ordinary Arabic range skip this check.
- Iqra reuses the first upright scan in memory. The isolated OCR worker checks up to 12 eligible line crops in one batch. Lanczos resampling produces three versions at 40% height and 40%, 32% and 26% width. The first two get white borders of a quarter of the new height, the last gets 15%. The original crop shown to the reader stays unchanged. A missing or timed-out batch leaves the comparison as it was.
- Each eligible reading must score at least 80 out of 100 and change exactly one word-final `ى` to `ئ`. Every other character, number, space and mark must agree. If different words qualify, Iqra withholds the proposal. There is no spelling substitution during import, save or export.

### Check disputed Arabic words

An ordinary second reading can drop a hamza in a name, as in `أحمد` becoming `احمد`, or change the dots on a letter. When the saved line has strong support, **Check dots and vowel marks** keeps the printed crop visible but offers no replacement. You can still type a correction.

Up to six disputed lines share the same crop request as the 12 matching lines above. Only a single changed Arabic word qualifies. Changes to digits, vowel marks, punctuation, several words or an added final hamza stay outside this check. Uncertain scans, mixed scripts and Jawi skip the vote.

- If any crop reproduces the proposed line, keep the proposal. Otherwise, withhold it when at least two of three readings match the complete saved line at 80 or higher.
- For a single lost initial `أ` or final `ئ`, also withhold the proposal if all three readings score at least 70 and reproduce the same saved word at the same position, with equal word counts and at least one exact saved sentence.
- Missing or inconclusive evidence leaves the existing comparison alone. No text changes without the reader's approval.

### Check a capital I

When Indonesian is enabled, including automatic recognition with Indonesian installed, a second reading can mistake a word-initial capital `I` for a lowercase `l`. If that single change before a lowercase Latin letter is the only difference, Iqra flags the line and leaves the correction to you. For example, the second reading of a printed name changed `Iwan` to `lwan`. The opposite direction can still appear as a proposal.

If both readings show `la`, check the scan. The printed word could be the pronoun `Ia` or the musical note `la`. Use **Find other uses** before editing to check other occurrences individually. Select a word in the correction field first to search for that word.

## What the checks protect

- A request runs on one local page and checks the saved revision. It leaves the PDF, chapters, downloads and undo point intact. Save existing edits before starting.
- The reader matches complete words to a unique, unchanged passage on the selected sheet. Repeated and overlapping matches, paragraphs with note links, text already changed beyond an exact match, headings and preserved images stay out of line replacement. Use **Edit chapters** or **Retry page** when a line cannot be matched.
- The crop comes from the PDF or the temporary upright scan used during recognition. A second reading comes from a different sampling scale with adjusted contrast, or from a cleanup pass withheld from automatic import. A cleanup pass that disputed a number or name still needs explicit approval.
- The comparison checks at most 180 source rows and displays up to 80 verified crops, prioritizing disagreements. An ambiguous or low-confidence alternative remains unavailable. A line can still be corrected by hand. This feature does not guarantee that every OCR error is identified.
- The editor applies corrections in descending order of their position in the original block. The existing inline editor preserves unrelated runs. The deskewed RTL paragraph guard requires a tighter gap after a complete sentence when the page has no recurring line-spacing evidence. Normal RTL wraps keep the previous spacing rules.

## Reproduce

Run from the repository root with all five local recognition models. Run the browser fixture with an [isolated library](AI_CONTEXT.md#browser-tests-in-a-separate-library).

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR IQRA_SCAN_MATRIX=1 .venv/bin/python -m pytest -q -s tests/test_scan_cleanup.py tests/test_line_review*.py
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

All 20 printed lines aligned with saved passages. EPUB and KEPUB contained the saved paragraphs in order for all five examples. Three character errors remained after import in the 757 characters. The retry recovered a missing English space. The Indonesian I/l ambiguity was flagged even though both readings agreed. The extra readings offered the correct final hamza on Arabic line 3. No other line in the five examples received a hamza suggestion.

### Arabic controls

The independent check in `test_line_review_hamza.py` uses 32 other original sentences at 18 and 24 points in the default typeface and 23 points in Noto Naskh Arabic. It also uses 30 lines from the earlier rotated, skewed and faded fixtures. These are 126 line renderings with repeated text across conditions. Tests compare the exact same two initial readings with the extra check disabled and enabled.

| First two readings | Lines | One crop width | Three crop widths |
| --- | ---: | ---: | ---: |
| Already correct and in agreement | 76 | 0 | 0 |
| In agreement with one missing final hamza | 30 | 11 correct | 21 correct |
| In agreement with a different error | 1 | 0 | 0 |
| Different or unmatched | 19 | 0 | 0 |

Nine errors still received no suggestion. The 80 eligible lines in 29 batches took 672–705 ms in the earlier single-width trials and 1,784–1,914 ms in two three-width runs with the Arabic reader already loaded. Both initial readings of the original sample rated the wrong word 92 out of 100. A generic line threshold of 92 or below would also have flagged 69 of the 76 correct agreements.

### Additional print controls

[The new controls](../tests/test_line_review_controls.py) include 24 original Arabic sentences printed at three settings. A further 12 sentences printed at two settings were held aside while choosing crop sizes. The table counts only suggestions from the extra readings. The time columns separate the first two OCR passes from line matching, crop preparation and extra readings. Measurements use the local test process and exclude PDF generation, worker launch by the app and human review.

| Arabic type | Lines | Correct agreements | Hamzas recovered | Incorrect suggestions | Two passes | Comparison |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default 24 pt | 24 | 16 | 3 / 5 | 0 | 1,059 ms | 362 ms |
| Default 18 pt | 24 | 17 | 3 / 5 | 0 | 884 ms | 350 ms |
| Noto Naskh 23 pt | 24 | 16 | 5 / 6 | 0 | 907 ms | 363 ms |
| Default 20 pt, held aside | 12 | 6 | 5 / 5 | 0 | 437 ms | 207 ms |
| Noto Naskh 20 pt, held aside | 12 | 6 | 4 / 5 | 0 | 426 ms | 196 ms |

The table measures the matching-line check from cycle 10. The [disputed-word check](#disputed-reading-results) was measured separately.

The Indonesian controls cover 16 sentences printed at 14 and 19 pt in two fonts. Times retained all 16 initial pronouns. Helvetica misread all 16 as `la`. Both fonts retained eight intentionally lowercase notes each. The new guard withheld two incorrect proposals in Helvetica, one for `Ibu` and one for `Iwan`. The reverse correction from `lbu` to `Ibu` was still available. There were no incorrect proposals left in the 64 controls. The first two readings took 2,547 ms for Helvetica and 2,542 ms for Times. Comparison added 8 ms per font.

A separate Indonesian-only Tesseract raw-line experiment at 60% scale with 12% white padding recovered 11 of 15 agreed pronoun errors on the new Helvetica lines and all six earlier pronoun errors. It also proposed wrong capitals on five of eight correctly lowercase Helvetica lines and three of eight Times lines. That experiment stays out of the app. These synthetic results cannot predict other fonts or print quality.

### Disputed reading results

The [extra Arabic pages](../tests/test_line_review_disputes.py) repeat 32 new sentences in four settings. A second reading can improve a wrong line, damage a correct line or disagree with both the first reading and the print. The table counts just these disagreements. The first two rows reuse the test sets above.

| Printed lines | Useful proposals retained | Harmful proposals withheld | Both readings wrong, proposals withheld |
| --- | ---: | ---: | ---: |
| Earlier 126 Arabic lines | 2 / 2 | 15 / 15 | 1 / 2 |
| Additional 96 Arabic lines | 2 / 2 | 4 / 4 | 0 / 1 |
| Default 22 pt, 32 lines | 1 / 1 | 2 / 2 | — |
| Default 16 pt, 32 lines | 2 / 2 | — | 1 / 1 |
| Noto Naskh 21 pt, 32 lines | 1 / 1 | 1 / 1 | 0 / 1 |
| Noto Naskh 19 pt, 32 lines | 2 / 2 | — | — |
| All 350 lines | 10 / 10 | 22 / 22 | 2 / 5 |

Three proposals remained incorrect where both initial readings were wrong. A separate Jawi check retained all 34 lines across five difficult sheets and one original story page without running Arabic votes. Continue checking the printed crop, especially where a proposal looks plausible.

In a separate API check, the third line of a 24 pt Arabic scan kept `هادئ` and no longer offered `هادى`. The fourth line still offered the correct `القارئ`. Opening review left the book unchanged. After accepting that one edit, both downloaded files matched the saved paragraphs and the original PDF bytes were unchanged.

One local replay used the same first two OCR passes for both comparisons and alternated their order across 85 pages. Setting `MAX_DISPUTE_CHECKS` to zero in the test process yielded 213 crops in 81 batches and 5.340 seconds of comparison time. The six-line cap yielded 244 crops in 83 batches and 6.050 seconds. The difference was about 8.4 ms per page. This excludes the initial OCR passes, PDF preparation and human review.

### Earlier difficult pages

The original 25-page matrix kept all 125 expected paragraph boundaries, including the previously merged pair on the skewed Jawi sheet. The 16 character errors in 6,135 characters remained after automatic extraction. No page unnecessarily became an image. A separate local review of the affected pages offered the correct readings for all ten character differences on the skewed English page, including the disputed number. On the Indonesian pages a retry corrected one character. Five instances of lowercase l in place of uppercase I persisted in both readings and were flagged for manual comparison. This is evidence from synthetic pages with known originals. It does not predict accuracy or editorial effort on other PDFs.

### Read the difference

Highlighted, underlined words differ between the two readings. The highlight covers an entire word to preserve connected Arabic letters and combining marks. Numbers, punctuation and spelling can change. Check the scan. The correction field starts with the saved version. Using **Keep saved text** removes that line from the pending edits.

At 360 px the [browser checks](../tests/browser/line-review.spec.cjs) compared a number and a final hamza. They cancelled the Arabic suggestion, reopened it, accepted it, saved the draft and inspected both new archives. All neighboring paragraphs and the original source bytes stayed unchanged.
