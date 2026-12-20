# Reading unequal columns

A title and two newspaper columns can contain every expected word while the reader alternates between two unrelated articles. Reading order needs its own check. **Compare PDF** shows the original beside the paginated preview. **Find in book** can jump to the first words of the second column.

## How Iqra chooses a reading order

The existing centered-column check runs first. If it finds no columns, [the second check](../backend/columns.py) looks for a clear strip of white space between two groups of ordinary body text. It needs at least five long lines per side and four aligned starts per side within the shared vertical range. It measures the gap between the end of the left column and the beginning of the right.

A heading across the top comes first. A heading confined to the left column stays with that column. A substantial second heading that crosses both columns in the middle of the page makes the reading order uncertain. Automatic mode preserves that sheet as an image. The original PDF remains available.

Scanned text, right-to-left text, drawings, pictures and unresolved rotations do not enter the new detector. Existing rules for contents, indexes, tables and complex layouts still apply. Two lists of short labels or dates alone are insufficient evidence.

## Regression checks

Run these tests from the repository root and use the [isolated browser setup](AI_CONTEXT.md#browser-tests-in-a-separate-library) for the [reader test](../tests/browser/uneven-columns.spec.cjs).

```sh
.venv/bin/python -m pytest -q tests/test_uneven_columns.py tests/test_column_guards.py
```

The [fixture](../tests/test_uneven_columns.py) draws the rows in shuffled order on a 612-point sheet. The second column starts at 267, 325 or 372 points. Five of seven cases failed before the fix. All seven now pass.

| Layout | Verified result in the saved book, EPUB and KEPUB |
| --- | --- |
| Wider right column, wider left column and centered control | Title, 12 left paragraphs, 12 right paragraphs. Four italic lines remain italic. |
| Short heading on the left | Heading between left paragraphs 6 and 7. No interruption on the right. |
| Mid-page heading across both columns at all three widths | One preserved sheet. Twelve image regions compared with the PDF. Each export contains the exact saved sheet. |

Ten additional geometry tests cover the clear gap and nine misleading patterns. The browser test compares the 24 paragraph markers at 1,280 and 360 pixels, visits the first right-column paragraph and checks that neither the saved project nor the source PDF changed.
