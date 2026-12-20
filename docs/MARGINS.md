# Running titles beside printed page numbers

A running title may sit beside the printed page number in a single line of PDF text. A space alone used to defeat margin cleanup. On the [six-page ferry example](../tests/test_numbered_margins.py), the sentence beginning on the first page stopped at *through the*. The text from the second page continued after *THE MIDNIGHT FERRIES 1* instead. The same error appeared in both downloads.

## When the line can be removed

The [native margin check](../backend/numbered_margins.py) looks for a small, isolated line entirely within the outer 10% at the top or bottom. At least two lines of ordinary body text must appear farther inside the page. The number at either end of the title must be between 1 and 999.

The words, vertical position, type size and difference between the printed number and PDF page number must agree on at least three nearby selected pages. An inconsistent number remains visible. A match to the embedded PDF title or author permits a single space before or after the number. Without that credit, the title must be uppercase with a wider gap, and printed numbers must alternate at opposite outer edges on at least three pages per side.

Four-digit years, ordinary paragraph type, crowded notes, large headings and isolated labels are left to the existing layout checks. A link over the title protects it. A link elsewhere on the page does not affect cleanup. Scans, pictures covering the sheet, contents and indexes have separate rules. A short retry may retain a running title if it lacks enough supporting pages. Turn off header cleanup to keep the printed lines.

## Compare the result

Run these tests from the repository root.

```sh
.venv/bin/python -m pytest -q tests/test_numbered_margins.py tests/test_press_ready_pdf.py tests/test_linked_layouts.py tests/test_scan_margins.py
```

The [reader comparison](../tests/browser/printed-lines.spec.cjs) uses a source with alternating left and right footers. Page 2 finishes the first page’s sentence while retaining its own first paragraph and source destination. The saved book and both editions have 13 paragraphs and 164 words. Five paragraphs span consecutive pages. The PDF remains unchanged.

EPUBCheck reported zero errors and warnings for all six downloads of the mirrored footer, mirrored header and uncredited title examples.
