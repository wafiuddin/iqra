# Read a printed footnote

Select a raised number in the reader to follow its note to the end of the chapter. Choose **Back to text** to return. In a downloaded book the number or return arrow on the note leads back to the passage.

## When the number and text share a font

In one test PDF, two ordinary numbered notes became one body paragraph. In another, a bold first number and a plain second number made both notes appear under the first reference. Both ebooks could pass structural validation.

Iqra now checks the [printed rows](../backend/print_layout.py) before grouping them. A plain marker can be a number from 1 to 999 followed by whitespace, with an optional period or closing parenthesis before the space. The printed punctuation stays in the note.

- The notes must form a detached, aligned group of smaller text low on a native page. A wrap can be indented. A distant caption or footer makes the grouping uncertain.
- Each note needs one matching superscript in the body. Numbers must run consecutively and in the same order as the references. An apparent exponent after a number or a short unit is weak evidence.
- A single plain note also needs a short horizontal rule aligned just above it.

When the evidence conflicts, Iqra keeps the text in reading order without guessing the links. Numbers in a separate style still have their own detection path. OCR, multicolumn pages and Arabic-script layout recovery stay outside the new rule. For an existing book, compare the affected pages in [Preview changes](PREVIEW_CHANGES.md) before replacing any edits.

## Check a conversion

[The PDF tests](../tests/test_plain_notes.py) create two versions of the same page. In the first, both numbers share their lines with the note text. In the second, the first number is bold. Each version must yield two saved notes with two forward links and two returns. The second note ends with the italic words *ground after the storm.* Compare the [reader and PDF](../tests/browser/printed-lines.spec.cjs) and [downloaded links](../tests/test_reading_links.py) independently. A simulator cannot confirm whether a particular e-reader opens a popup or jumps to the end of the chapter.
