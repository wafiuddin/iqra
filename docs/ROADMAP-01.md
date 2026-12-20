# Iqra roadmap

A good first edition should take one import and one download. If a page needs attention, help the reader make the smallest safe correction. Keep the original PDF, local processing and offline access.

## Where we are

| Shipped locally | Evidence |
| --- | --- |
| Review by source page and resume later | All 35 flagged pages were reachable. Review made no changes to the downloads. |
| Correct text, undo rebuilds and retry individual pages | Two footnotes survived a spelling correction. Undo recovered a Jawi edit, chapter split, custom cover and matching downloads. Replacing page 12 preserved edits on 11 and 13. |
| Recover printed contents and illustrated prose | 19 confirmed new links, no wrong links in 48 test rows. Nine extra paragraph breaks fell to zero in the four English examples. |
| Retry difficult scans | Across 25 synthetic pages, 16 character errors and one Jawi paragraph merge remained. No unnecessary image fallback occurred in that set. |
| Read comics and manga | Whole sheets by default. Optional halves matched every pixel of the preserved page, including the centre. Both reading directions passed. |
| Convert multiple books | Separate uploads, progress, pause before transfer, cancellation, retry and restart recovery. A bad PDF left earlier downloads intact. |
| Check exported books | The eight examples cover 33 source pages. All 16 books passed EPUBCheck. EPUB and KEPUB matched across 304 screen pairs at eight sizes. The [device kit](DEVICE_CHECKS.md) adds a ninth story for note jumps and returns. |

See the [validation report](VALIDATION.md) for conditions and limits. These are software results. **Physical e-reader verification is still open.**

## Next milestones

Work through the following in order. Keep each change independently testable and commit it with its regression tests and documentation.

### 1. Verify on physical e-readers

Start with a device that supports both formats. Transfer one format at a time. Record model and firmware, then repeat the supported checks on a second reader with a different screen size. Use the [checklist](DEVICE_CHECKS.md) for reading position, font changes, page turns, cover, contents, linked notes, Arabic and Jawi rendering and graphic zoom.

**Done when** each supported device and format has a recorded result. Mark unsupported actions separately. For a failure, record the first affected screen, reproduce it with an original fixture and preserve a regression test. Keep serial numbers and personal documents out of reports.

### 2. Review uncertain OCR lines

Start with the remaining English numeral, Indonesian letter confusions and skewed Jawi paragraph break. Compare the source line, initial recognition and retry. Surface disagreements about digits, names, dots and vowel marks. Let the reader accept one suggestion or keep the original without replacing the rest of the page.

**Done when** at least one new, independently authored page per language has been checked. Report character edits, boundary errors, unnecessary image fallbacks and runtime by language. Retain the current 25-page test, 125 expected boundaries and exact clean Arabic and Jawi examples. No automatic substitution of a disputed name or number.

### 3. Reduce work on long and previously edited books

Start with one imported book that predates cross-page tracking. Reconstruct boundary evidence from the source without publishing new chapters. Offer a comparison when a saved paragraph cannot be mapped confidently. Retain review decisions on demonstrably unchanged pages after a local replacement.

**Done when** edits, formatting, note returns and reading position survive retry and undo on an older edition. Updating one page in a 100-page fixture must leave every unrelated block and its reviewed state intact. Uncertain boundaries require an explicit choice. A whole-book rebuild still starts a new review.

### 4. Bring the preview closer to exported books

Offer an optional view of the actual validated EPUB or KEPUB at compact and large grayscale screen sizes. Keep the adjustable reading preview available for unsaved work. Use device observations from milestone 1 to select useful presets. Label simulated screens clearly.

**Done when** comparison opens at the corresponding chapter or source page, disables old exports after edits and retains position when switching views. Test narrow screens, enlarged type, Arabic marks, note returns and landscape art. Confirm that opening a preview creates no new project.

### 5. Improve complex non-fiction and comics

Start with a page containing a table, multi-column body text and a caption. Reflow safe paragraphs around a preserved table crop. For asymmetrical comic spreads, let the reader move the split line and see the result before saving. Default to the full drawing.

**Done when** cells and captions are accounted for once, links and chapter boundaries remain intact, and each pair of split images reconstructs the preserved sheet pixel for pixel. Test both directions, odd widths, rotated input and undo.

### 6. Make large libraries easier to manage

Measure a long text book, an image-heavy scan and a mixed queue before changing limits. Show disk usage for the PDF, current edition and undo point. Add an opt-in portable backup and restore flow, then offer a single download of completed books in a chosen format.

**Done when** an interrupted import is recoverable, a backup restores to a new library without overwriting an existing ID, and an incomplete job never enters a download bundle. Report elapsed time, peak simultaneous memory and disk use. Keep the existing upload and page limits until measured evidence supports changing them.

## Release checks

- Start with the closest failure fixture. Compare source, saved blocks, browser preview and both downloads. Follow the [AI guide](AI_CONTEXT.md#verify-a-change).
- Run the eight samples and the five-language scan matrix. Count missing and duplicated passages, wrong links, extra and missing paragraph breaks, clipped drawings and incorrect character substitutions separately.
- Measure time to checked downloads on the same machine and corpus. For editorial work, count actual reader changes per 100 PDF pages and record review minutes separately. The automated checks do not measure human proofreading time.
- Keep the source PDF unchanged. Use synthetic or explicitly shareable material for any public fixture, screenshot or report.
