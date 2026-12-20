# E-reader checks

Use original samples in a fresh library. Physical device checks are pending. A software rendering pass cannot establish what a particular device or firmware displays.

## Prepare the test books

From the repository root after [setup](../README.md#quick-start), run the following command. The destination must be new. Omit `--save-to` to check the eight samples without keeping files.

```sh
.venv/bin/python scripts/check_samples.py --save-to "$(mktemp -d)/iqra-books"
```

The script uses the app's API in memory with an isolated temporary library. It checks the PDFs, saved text, chapter navigation, both downloads, EPUBCheck results and grayscale rendering at eight sizes in MuPDF. It compares each graphic page in 12 regions. Extra and missing English paragraph breaks are reported separately from text retention. Use the [browser suite](AI_CONTEXT.md#browser-tests-in-a-separate-library) to check reader controls and the paginated preview.

Timings run from generation through validation and loading the source PDF. Peak child RSS is a process high-water mark reported by the operating system. It excludes the checking script and does not sum concurrent processes. These short samples cannot predict the cost of a long scan.

## On the device

Transfer one supported format at a time to avoid duplicate library entries. Keep the full `.kepub.epub` extension. Use the accompanying PDF for comparison.

1. **All eight books** — Check author and title, open the cover, turn forward twice, then back. Close and reopen mid-book. Verify the saved position and absence of a blank or repeated cover.
2. **moon, tide, cloud, garden** — Use Contents to visit each chapter. Increase the font size twice, then decrease it. Check that paragraphs continue cleanly and the illustration and caption in the second chapter of *The Moonlight Post Office* remain together.
3. **arabic, jawi** — Compare the first paragraph of each chapter with PDF pages 2–4. Check joining, dots, vowel marks and punctuation before and after resizing. Confirm forward turns advance right to left.
4. **comic, manga** — Confirm four uncropped pages, one per screen. Check the outer panel borders and the lettering on page 3. Zoom, pan and return to fit. The color comic advances left to right. The monochrome manga advances right to left with English dialogue.
5. **note** — The optional save step adds *The Lighthouse Postcard* as a separate fixture. Follow the superscript after “lighthouse” to the note about seven red flashes. Use the return link or close the pop-up and confirm the same sentence is visible.

Record each format separately. Use **pass**, **fail**, **unsupported** or **untested**. For a failure include the first affected PDF page and repeatable steps. Keep personal documents, serial numbers and account details out of reports.

| Model | Firmware | Format | Sample | Check | Result | Observation |
| --- | --- | --- | --- | --- | --- | --- |
| — | — | — | — | — | Untested | No physical device result recorded |

## Recording results

The saved kit includes `device-checks.csv` with 76 checks across nine books and both formats. Copy the sheet for each device and fill in the model and firmware. Every row starts as untested. Record unsupported features separately. A successful software render must never change this file to a pass.
