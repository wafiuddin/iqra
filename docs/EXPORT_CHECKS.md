# Checking a download against the saved book

New exports receive two separate checks. EPUBCheck or the built-in structural checks look for format errors. Iqra then reads the completed archive in spine order and compares it with the saved chapters. This runs locally during export, including retries, rebuilds and restoring backups.

## What the counts mean

A block is one saved heading, paragraph, quotation, list item, printed contents or index entry, note or image. An image with a caption counts as one image block. Repeated illustrations count each time they occur. Generated headings, an independent cover and the KEPUB layout page add no saved blocks. A source sheet used once as an opening cover still counts. Separate spread halves count individually.

The comparison checks text and block order, printed labels, punctuation, accents, image references, supplied descriptions, captions and image bytes. It reads one spine document at a time and compares distinct image files in 256 KiB chunks. It allows layout whitespace changes, KEPUB position spans and generated return symbols. Missing or extra paragraphs still fail.

The [quality setting](EXPORT_QUALITY.md) determines which image bytes are valid. Original quality keeps the saved bytes. When an optimized JPEG passes the local detail checks, the exporter records its digest for the duration of the job. Both finished files are checked against the source or its approved encoding. A separate verification run can reproduce the encoding from the saved source. Identical artwork can share a file while still counting once per reading occurrence. A split page retains each side's filename even when the halves are identical.

A match verifies the saved reading content in that file. It cannot identify an OCR error already in the saved text, judge the original reading order, verify each style or predict a device's pagination. Compare scans against the PDF. Follow key links in [File preview](FILE_PREVIEW.md).

## Printed contents and notes

A link can point to an existing chapter and still take the reader to the wrong passage. The content check builds a map from saved source pages to their reading sections independently of the printed links in the archive.

- Each linked contents row must lead to the saved PDF page. A page entirely contained in a paragraph that began on an earlier sheet shares the earlier destination. A block starting on that page takes priority. Rows without a confirmed destination or pointing outside the selected range stay plain.
- A footnote needs one matching superscript reference in the same chapter. Iqra checks the reference and its destination, the note ID, the return destination and the accessible return label. It accepts a generated return arrow for an unnumbered note.
- An orphaned note, a duplicate reference, an edited paragraph with stale formatting or a reference separated from its note by a chapter split must not gain a link.

## Source page positions

The [position check](../backend/reading_positions.py) compares the numbered page list with the saved reading order. It keeps distinct labels when a joined paragraph covers several pages. KEPUB position spans around a label do not change its meaning.

For resizable text, the marker belongs at the start of the first saved block for each PDF page. Iqra checks its number, accessible label and page-break role. An automatically added chapter title does not own that page. For full-page artwork the marker belongs to the sheet itself. Both halves of a split spread retain the PDF page ID, with the page list pointing to the first half in reading order. A separate cover adds no extra page number.

Reader software can still vary in how it positions a destination. Check important jumps at your preferred font size.

## Chapter titles and destinations

Iqra reads the chapter lists used by newer and older e-readers. The EPUB navigation document and the NCX file must each match the saved chapter titles and the first reading document of each chapter, in order. The check also covers the selected navigation files, NCX book title and play order, and the XHTML title of every reading document.

Two chapters may have the same title or start on the same PDF page. They still need separate entries. A chapter with a split spread has one entry leading to its first half in reading order. Both halves carry the chapter title. A separate cover carries the book title. Choosing an interior map as a cover keeps that map in its original chapter too.

## Library details and page turns

An e-reader can show the wrong author in its library even when every chapter is correct. Iqra checks the title, creator, language and text directions in the package file. A blank author stays uncredited. An editor or compiler keeps that role while the saved name matches the detected credit. A replacement name gets the default author role.

Page turns follow the manual setting first. Automatic mode uses the PDF's reading direction when available, then the book language. A Jawi book can still turn left to right. An English comic can turn right to left. Iqra checks this independently of the text direction.

## Inline emphasis

The [style comparison](../backend/inline_styles.py) checks which characters carry bold, italic and superscript markup. Moving bold to a later occurrence of the same word changes its meaning. So can losing a raised reference number. The comparison covers headings, prose, quotations, lists, printed contents and index entries, notes and captions.

KEPUB may split one italic passage into several reading positions. Matching ranges still pass, including adjacent runs with the same style. The check ignores layout whitespace and generated note-return arrows. It uses plain text when edited words no longer match their saved formatting. The check does not predict how a reader's fonts will display emphasis.

## Block structure and direction

The [block comparison](../backend/block_semantics.py) checks the language and base direction of each reading document. It then checks heading levels, quotations, bulleted lists, printed contents lists and notes. A paragraph can inherit the right direction from its quotation. An English title in a Jawi contents list can run left to right while the row and its numeric label follow the book. The check also covers index text and captions.

Full-page artwork and separate covers have no text blocks to inspect. The image, source position and document checks still apply. These checks cannot confirm a particular font, line break or indentation on the device.

## Illustrated sheets and split pages

For a book made entirely of full sheets or split halves, Iqra checks that the file requests a fixed layout with one sheet per screen. It also checks individual spine entries for conflicting layout or spread settings. Adding an editable caption or prose keeps the edition reflowable.

Every fixed sheet, including a separate cover, needs a viewport that matches its image width and height. Two halves of a spread may have different widths. After verifying the image bytes for the chosen preset, Iqra reads the archive image header once and reuses those dimensions wherever that image appears. Reading the viewport dimensions requires only the header. The check cannot predict a particular device's zoom.

## When a check fails

The affected format stays unavailable. If KEPUB alone failed during a direct export, you can still download the checked EPUB. A failed staged replacement keeps the previous edition. Inspect the validation report. Section numbers count spine documents, including a separate cover. Item positions refer to the ordered text and image checks inside that section.

Older editions have no content counts. Generate the files again from the saved book for the new check. Iqra does not alter earlier downloads on disk.

## Regression evidence

The [mutation tests](../tests/test_fidelity.py) include punctuation, a reordered spine, a missing chapter, repeated or exchanged paragraphs, an omitted image occurrence, replaced PNG bytes, a missing description, a changed caption and a changed printed label. All 11 changed files passed structural checks. The new comparison rejected all 11. Separate [publication tests](../tests/test_export_checks.py) check that an unconfirmed file is never advertised, including in progress updates.

The [browser scenarios](../tests/browser/export-check.spec.cjs) cover old results, a failed pair, stale drafts and a 320 px dialog. The [studio check](../tests/browser/studio.spec.cjs) edits a real PDF and compares both displayed counts with the newly saved chapters before downloading the files.

The [reading-link cases](../tests/test_reading_links.py) independently alter seven details in EPUB and again in KEPUB. All 14 damaged files passed structural validation and the earlier content check. The new check rejects each one, including a return redirected to a different valid superscript. Eight more cases compare unchanged downloads against edited destination choices. The two valid controls include shared page labels, excluded destinations and unlinked notes.

In the [source-position fixture](../tests/test_source_destinations.py), moving a marker from a heading to a note preserved all 41 blocks and every link. Both altered files passed EPUBCheck without warnings. In MuPDF at 360 × 740 with 16-point text, the destination moved seven screens later in both formats. Iqra now rejects both changes. The fixture also checks missing lists, hidden markers, changed labels, redirected destinations and right-to-left spread halves.

The [chapter navigation fixture](../tests/test_chapter_navigation.py) uses a right-to-left atlas with a split river map and a separate cover taken from the final chapter. The three chapters begin on sheets 2, 3 and 5. Redirecting the second chapter to sheet 4 opens the wrong half of the spread. Ten altered files, including both versions of that redirect and changes to chapter titles, passed EPUBCheck without warnings. Iqra now rejects them. The tests also cover a matching opening cover, a custom cover, duplicate chapter names, shared source labels and downloads that agree with each other after the saved chapter was renamed.

The [package tests](../tests/test_package_details.py) change the Jawi title, replace an editor role with an author role and remove a manual page-turn override. All six changes across EPUB and KEPUB passed EPUBCheck without warnings. The comparison now rejects each one. The controls cover older books without a language or author field, edited names and overrides in both directions.

The [inline tests](../tests/test_inline_styles.py) start with a generated PDF containing two occurrences of “west”, three short italic sentences and a superscript. The saved italic passage becomes three KEPUB positions. Twelve altered files passed EPUBCheck without warnings, including a moved bold word and a full stop taken out of italics. Iqra now rejects all twelve. Fourteen more tests change saved formatting while leaving the files untouched.

The [block tests](../tests/test_block_semantics.py) use a mixed-language PDF and an edited appendix in English and Jawi editions. All 56 changed files retained the words and passed structural checks. Twelve also underwent EPUBCheck and passed without warnings. These included a lost quotation, a changed heading level, a numbered list replacing bullets and wrong directions for a paragraph, a printed page number and an index entry. The comparison rejects all 56 changes.

The [illustration layout tests](../tests/test_illustration_layout.py) split a landscape map at 44%, use a later sheet as the cover and repeat the square closing image. The seven fixed screens require six distinct image headers. All 24 altered files passed structural checks. Twelve also passed EPUBCheck without warnings, including the wrong width on one split half, a one-pixel error on the repeated image and a single sheet requesting a spread. Iqra now rejects all 24 changes.
