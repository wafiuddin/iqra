# Iqra improvement roadmap

**Goal** — A reader can drop in a PDF, download a good first edition and spend their time on the few pages that need a decision. Keep conversion local and keep the original PDF intact.

This is a proposed order of work. The [validation report](VALIDATION.md) records what has already been tested. The [AI guide](AI_CONTEXT.md#conversion-decisions-to-preserve) lists the behaviors each change should preserve.

## 1. Make review quick and corrections safe

Start with the reading experience after import. Keep automatic downloads available when a format passes validation. Routine OCR reminders and intentionally preserved comic pages should be easy to find without asking the reader to approve every page.

| Order | Improvement | How to tell it works |
| --- | --- | --- |
| 1 | **Review the next issue.** Group notes by source page. Put likely content loss and failed recognition first. Show routine notices separately. Let the reader open the PDF beside the matching text, mark the page reviewed, go back or resume later. | On a 35-page test with overlapping warnings, all 35 pages are reachable exactly once in the review list. The last page opens directly. Reloading resumes at the first unresolved page. A clean book requires no review clicks. |
| 2 | **Protect small corrections.** Preserve emphasis, superscripts and note links outside the edited text. If an edit changes the reference itself, show the affected pair and keep the note readable. | Correct one word in a paragraph with two footnotes. Both jumps and returns still work in the preview, EPUB and KEPUB. Deliberately deleting a reference leaves no broken link. |
| 3 | **Undo a rebuild.** Keep the last saved edition locally while preparing a replacement. Protect unsaved drafts, show what will change and offer a one-step restore. | After a chapter split, a Jawi correction and a custom cover, simulate a failed rebuild and undo a successful one. Recover chapters, settings, cover, reading position and matching downloads. Never offer stale files as current. |
| 4 | **Retry one page.** Let the reader compare a new OCR result, reflowed text or the original page image before accepting it. Check adjacent paragraphs, references and chapter boundaries first. | Retrying page 12 leaves edits on pages 11 and 13 intact. If a paragraph or note spans the boundary, show the affected pages together. Canceling makes no changes. |

### First development task

The current [studio](../frontend/src/App.tsx) links only the first 20 pages of each note. Use the complete `warnings[].pages` arrays already supplied by [extraction](../backend/extract.py). Reuse the existing PDF comparison and navigation controls.

- Build a single list keyed by absolute PDF page number. Keep every explanation for a page together. Keep book-wide messages visible even when they have no page number.
- Add **Next issue**, **Mark reviewed** and **Undo**. Store progress locally per book and extraction revision. A new extraction invalidates old review decisions. Opening a book or downloading a file should not reset progress.
- Test overlapping notes, selected page ranges, older projects, right-to-left navigation and a narrow screen in [the browser suite](../tests/browser/studio.spec.cjs). Reviewing alone must leave the book and valid exports unchanged.

This first task can ship independently. Build a recoverable saved edition before allowing page replacements.

## 2. Improve the automatic result

| Priority | Work | Evidence to collect |
| --- | --- | --- |
| 1 | **Contents and chapter structure.** Match unlinked printed entries to unique, corroborated headings. Keep printed labels separate from PDF destinations. Leave ambiguous, repeated and excluded destinations unlinked. | Test roman front matter, multiline titles, duplicate headings, missing bookmarks and partial ranges. Count correct links, wrong links and unresolved entries separately. Require zero wrong links in the reference set. |
| 2 | **Illustrated prose.** Recover sentences that wrap around pictures while keeping captions and intentional paragraph breaks separate. Use the documented split on page 5 of the illustrated reference book to design a small synthetic case. | Compare paragraph boundaries, punctuation, image order and captions as well as word counts. Keep the previous text-retention and navigation checks. Include a nearby example where two paragraphs must stay separate. |
| 3 | **Difficult scans.** Trial rotation, deskewing and contrast correction on temporary copies. Compare OCR candidates for weak lines. Pay particular attention to Arabic marks, Jawi dots, Latin names and numbers. | Use unseen scans across English, Malay, Indonesian, Arabic and Jawi. Track character errors and paragraph breaks by language, plus unnecessary image fallbacks and runtime. Retain uncertain pages as images and keep review notes. |
| 4 | **Comics and manga.** Test double-page spreads, rotated pages and small lettering. Offer an optional split preview with the correct reading order and a way to retain the full spread. | A drawing across the center stays intact by default. A confirmed split preserves every panel, speech bubble and edge in both formats. Check left-to-right and right-to-left books. |

## 3. Check real e-readers and larger libraries

**Start device checks alongside the first milestone.** The existing evidence covers browser and software rendering. A physical e-reader remains unverified. Use the eight built-in books and record the model, firmware, format and result. Check each supported format for the first cover, page turns, contents, footnote returns, saved position, text resizing, Arabic joining, Jawi dots and graphic zoom. Record unsupported features separately. Turn each reproducible defect into a local test where possible.

After single-book recovery works, add a local batch queue with per-book progress, cancel, retry and restart recovery. Test a batch containing a clean novel, a scan, an illustrated book and a rejected PDF. A failed job must leave the remaining books and earlier downloads usable. Measure time and peak memory before raising upload limits.

## How to judge progress

Track the number of manual corrections per 100 source pages and the time from import to an acceptable edition on the same test books. Count missing or duplicated passages, incorrect links, broken paragraph boundaries and clipped artwork separately. A lower warning count alone does not establish an improvement.

For each conversion change, compare the source, saved blocks, preview and both exported files. Run the [existing regression checks](AI_CONTEXT.md#verify-a-change) in an isolated library, repeat the eight sample conversions and record any skipped checks. Add each new failure and its protecting test to the AI guide. Keep personal books and their screenshots out of the repository.
