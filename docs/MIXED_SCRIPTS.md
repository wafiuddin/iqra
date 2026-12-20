# Mixed scripts in EPUB and KEPUB

An English, Malay or Indonesian book can include Arabic and Jawi passages. Keep the book's main language and preferred page turns. Export chooses a reading direction for each passage, so the reader can move through a left-to-right book and read a quotation from the right edge.

## What export preserves

- The first strong Unicode letter sets the direction of a paragraph, heading, list item, quotation, caption or note. Opening punctuation and digits can precede the letter. Text with no strong direction inherits its surroundings.
- Chapter links, printed contents and index entries support Arabic-script titles. A Roman page label such as *xii* keeps its Latin order inside a right-to-left row. The underlying PDF page and chapter targets stay the same.
- Arabic and Jawi blocks use the bundled Noto Naskh Arabic font with its license. Latin-only books keep the existing stylesheet and omit the extra font. The publication language, spine order and page-turn setting remain independent of individual passages.
- The exported characters stay in logical order. The reading system positions punctuation and embedded Latin words such as *EPUB 2026*. A Latin-first sentence keeps its left-to-right base direction.

These rules apply to editable content. A preserved page retains the source image. Direction alone cannot recover a missing character map or determine the order of overlapping text.

## Reproduce the check

Run `.venv/bin/python -m pytest -q tests/test_mixed_epub.py tests/test_rtl_epub.py` with kepubify and EPUBCheck installed. The synthetic three-page PDF contains twelve paragraphs, three bookmarks, Arabic diacritics, Jawi letters, parentheses and numerals. The test covers `en`, `ms` and `id` with both default justification and start alignment across the cases. It compares the source bytes, saved paragraphs, navigation links, embedded font and actual glyph positions in the exported books.

All six downloads passed EPUBCheck with zero errors or warnings. MuPDF rendered each at 360 × 740 and 480 × 640 with a font size of 14. The following rounded horizontal coordinates come from the English edition at 480 × 640. Both formats gave the same readings. Coordinates increase from the left edge.

| Measurement | Before | After |
| --- | ---: | ---: |
| Jawi paragraph left and right edges | 41–130 | 353–439 |
| First Arabic letter and final period of the line containing *A4* | 53, 187 | 434, 291 |
| Opening parenthesis, closing parenthesis and final period around the name Zayd | 76, 174, 179 | 346, 325, 322 |
| English opening line left and right edges | 41–210 | 41–210 |

The regression checks compare the order and relative positions of glyphs to allow for font metrics. [Physical e-reader checks](DEVICE_CHECKS.md) remain open because firmware can override fonts and alignment.
