# Tables in reflowable text

Automatic mode can keep a ruled table as one sharp image while the text above and below it resizes. Look for the table note in **Conversion notes**. The caption sits under the grid and remains editable, including when it originally appeared above the table. The image description contains the cells in row order. Within the grid, the printed characters stay at their original positions and cannot be selected or resized individually.

## When a crop is safe

- Use native horizontal text, a single measured grid and a short numbered caption beginning with *Table*, *Jadual* or *Tabel*. Require space around the frame and enough surrounding prose to justify reflow.
- Account for each text line once. Every cell must contain text and each cell line must belong to one cell. Require independent reading order above and below the table. When two columns overlap vertically, require a confirmed gutter before reading the left column and then the right.
- Keep the existing fallback for unclear layouts. Empty or merged cells, text crossing the frame, adjacent artwork, active annotations, scanned sheets and rotated pages cannot use this crop. A table on its own stays together. Check any link warning against the PDF.
- Preserve explicit layout choices. Keep original page images in **Preserve every page**. Explicit **Reflow the text** can change a table's layout.

## Regression checks

The synthetic four-page fixture in [test_table_layout.py](../tests/test_table_layout.py) includes a linked contents page. On the second page the PDF interleaves left and right lines in its drawing order. Before this change the entire sheet was an image. The new result retained all 20 prose lines in reading order, one italic caption, all nine cells and a single chapter heading. The 1332 × 336 PNG matched the original PDF crop pixel for pixel, including all four edges. Both downloads contained the same PNG, cell descriptions, caption and working chapter target. EPUBCheck reported no errors or warnings for either file.

The [browser test](../tests/browser/table-layout.spec.cjs) followed the printed contents entry and returned to it in Chrome at 1360 px and 360 px. The table and caption fit on the same reader screen at both widths, including four text-size increases on the phone layout. These are software checks. Physical device rendering remains unverified.

Treat staggered short columns as ambiguous. A previous trial could interleave them even though the text count was correct. Keep the old whole-sheet [ruled table test](../tests/test_layout.py) and the adjacent failure cases alongside the mixed example.
