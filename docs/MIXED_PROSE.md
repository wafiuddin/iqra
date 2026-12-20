# Latin and Arabic-script paragraphs on one page

A single page containing six separate English, Arabic, Indonesian, Malay and Jawi passages used to become one image. The original check treated a Latin line without Arabic glyph information as evidence that the Arabic reading order was uncertain.

[Extraction](../backend/extract.py) now checks the two scripts separately. Each Arabic-script row must pass the [native glyph checks](../backend/native_rtl.py), including the order of embedded labels and numbers. Each ordinary line must contain only Latin letters apart from punctuation, numbers and other nonletters. Every row needs at least three letters.

The rows must run horizontally. A change of script needs a gap of at least three quarters of the larger adjacent font size. The horizontal ranges covered by the two scripts must overlap by at least the smallest text size. These checks prevent two staggered columns of short labels from becoming one alternating passage.

Automatic mode still keeps the original sheet for uncertain inline order, missing glyph mappings, columns, parallel baselines and ambiguous line breaks. OCR, rotation, links, annotations and artwork also exclude this recovery. The right-to-left review note remains. Use **Compare PDF** to check punctuation, digits and dots. Forced reflow keeps the complexity warning for uncertain text.

## Wrapped paragraphs

Two or more lines can belong to one paragraph when their script, margin, spacing and font size agree. The first line of each pair must end mid-sentence and reach at least 85% of the widest line in that script. Latin text needs consecutive lines of the same PDF text block with a lowercase continuation. Arabic and Jawi can occupy separate PDF blocks when both lines pass the glyph checks and share a right margin.

These checks are conservative. A full stop, a capitalized Latin continuation, an indentation or a short first line can keep the whole page as an image. A close change of script still needs review. A line ending in an embedded label such as *PDF 2026* stays in its original paragraph.

## Reproduce the comparison

Run the [fixture](../tests/test_mixed_prose.py) and Arabic-script controls from the repository root.

```sh
.venv/bin/python -m pytest -q tests/test_mixed_prose.py tests/test_mixed_wrapping.py tests/test_native_rtl.py
```

The six paragraphs remain editable in printed order even when the PDF draws the lines out of order. The saved book, EPUB and KEPUB keep the Latin italics, Arabic quotation marks, Jawi letters and embedded *PDF 2026*. Both formats passed EPUBCheck with zero errors and warnings. The tests also compare twelve regions of each preserved page against the source and verify the image in each download.

The [wrapped example](../tests/test_mixed_wrapping.py) has nine printed lines and six paragraphs. Before cycle 17, one line wrap in any of English, Arabic or Jawi turned this page into an image. Forced reflow recovered the words but still warned about uncertain order. The updated checks recover all 61 words in the original and shuffled layouts. They also cover three-line prose and twelve cases that should remain images. EPUBCheck found zero errors and warnings in both formats for the original, shuffled and closely spaced mixed-script examples.

The [reader check](../tests/browser/mixed-reader.spec.cjs) follows the same PDF through import, comparison and both downloads in an [isolated library](AI_CONTEXT.md#browser-tests-in-a-separate-library). See [mixed-script exports](MIXED_SCRIPTS.md) for paragraph direction and font handling.
