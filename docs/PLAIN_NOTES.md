# Read a printed footnote

Select a raised number in the reader to follow its note to the end of the chapter. Choose **Back to text** to return. In a downloaded book, the printed number at the start of the note leads back to the passage. This also works when the number is bold, italic or in Arabic-Indic digits. A note without a distinct leading number has a return arrow.

Compare the two numbers in **Two numbered footnotes** in the [offline examples](READING_PROOFS.md). The first is bold and the second is followed by a period. The period stays outside the link. Try both numbers in the downloaded book.

## When the number and text share a font

In one test PDF, two ordinary numbered notes became one body paragraph. In another, a bold first number and a plain second number made both notes appear under the first reference. Both ebooks could pass structural validation.

Iqra now checks the [printed rows](../backend/print_layout.py) before grouping them. A plain marker can be a number from 1 to 999 followed by whitespace, with an optional period or closing parenthesis before the space. The printed punctuation stays in the note.

- The notes must form a detached, aligned group of smaller text low on a native page. A wrap can be indented. A distant caption or footer makes the grouping uncertain.
- Each note needs one matching superscript in the body. Numbers must run consecutively and in the same order as the references. An apparent exponent after a number or a short unit is weak evidence.
- A single plain note also needs a short horizontal rule aligned just above it.

## Dates and measurements on the next line

A line starting with *12 June 1931* or *3 nautical miles* can continue the preceding note. Iqra looks for an unfinished line, a small hanging indent, consistent type size and close spacing before joining the lines. A new matching superscript, a marker such as *12.* or *12)*, or a number aligned with the previous marker prevents this shortcut.

A numbered caption can also appear above the notes in the same small type. If there is a clear gap and the caption sits well to one side or above a short dividing rule, Iqra leaves it with the body when it has no matching reference.

When the evidence conflicts, Iqra keeps the text in reading order without guessing the links. Numbers in a separate style still have their own detection path. OCR, multicolumn pages and Arabic-script layout recovery stay outside the new rule. For an existing book, compare the affected pages in [Preview changes](PREVIEW_CHANGES.md) before replacing any edits.

## When the notes outweigh the main text

In a short PDF, the most common type size can belong to the notes. One test page had more characters in 9 pt type than in the 12 pt body. The converter treated three ordinary lines as headings and merged two notes into a paragraph.

If ordinary note matching fails, Iqra checks for a single short rule above a detached band. Two different lines of prose must carry matching references, and another line of regular prose must confirm the larger type and left margin. The complete set of references and notes must agree in reading order. Only then does the page use that larger size to classify its paragraphs. A caption stays separate. Headings on adjacent pages keep their original classification.

This check covers horizontal native text on a single-column page. It leaves uncertain examples, scanned pages, illustrations, tables and pages without a clear dividing rule to the existing conversion rules. Use **Compare PDF** to check an unusual layout.

## Check a conversion

[The PDF tests](../tests/test_plain_notes.py) create two versions of the same page. In the first, both numbers share their lines with the note text. In the second, the first number is bold. Each version must yield two saved notes with two forward links and two returns. The second note ends with the italic words *ground after the storm.* Compare the [reader and PDF](../tests/browser/printed-lines.spec.cjs) and [downloaded links](../tests/test_reading_links.py) independently. A simulator cannot confirm whether a particular e-reader opens a popup or jumps to the end of the chapter.
