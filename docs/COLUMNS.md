# Reading unequal columns

A title and two newspaper columns can contain every expected word while the reader alternates between two unrelated articles. Reading order needs its own check. **Compare PDF** shows the original beside the paginated preview. **Find in book** can jump to the first words of the second column.

## How Iqra chooses a reading order

The existing centered-column check runs first. If it finds no columns, [the second check](../backend/columns.py) looks for a clear strip of white space between two groups of ordinary body text. It needs at least five long lines per side and four aligned starts per side within the shared vertical range. It measures the gap between the end of the left column and the beginning of the right.

A heading across the top comes first. A heading confined to the left column stays with that column. If a second heading separates two complete pairs of columns, the upper pair comes first. The second heading then introduces the lower pair. Each region can have its own margins.

Splitting the page into two regions requires one large heading with clear space above and below. Its lettering must reach into both columns in both regions. Each pair must independently pass the prose and spacing checks. Iqra checks that every line in each region appears once and that formatting keeps the text in order. The divider becomes a subheading within the chapter.

Some articles share a full-width introduction or conclusion. Iqra measures the two columns separately from those wide lines. The introduction must end above **both** articles and the conclusion must start below **both**. A short local heading inside an article stays a subheading. An explicit chapter label such as *Chapter 2* can still open a chapter.

Three articles can also look like two columns when the margins are uneven. Iqra checks for three parallel groups before using a two-column reading order. It reads down each verified group from left to right. If the third group looks like a sidebar, amounts or a partial article, automatic mode keeps the original sheet.

Automatic mode preserves the sheet when a likely divider has too little space, an uncertain margin, a sidebar, another crossing line, artwork, an active link or a change of direction. A preserved image keeps the appearance of a link without making it clickable. The original PDF remains available.

Scanned text, right-to-left text, pictures and unresolved rotations stay outside the detector. A separate check handles one [thin printing rule](#thin-printing-rules) on a pair of articles. Existing rules for contents, indexes, tables and complex layouts still apply. Two lists of short labels or dates alone are insufficient evidence.

## Regression checks

Run these tests from the repository root and use the [isolated browser setup](AI_CONTEXT.md#browser-tests-in-a-separate-library) for the [single pair](../tests/browser/uneven-columns.spec.cjs) and [divided page](../tests/browser/column-sections.spec.cjs).

```sh
.venv/bin/python -m pytest -q tests/test_uneven_columns.py tests/test_column_guards.py tests/test_column_sections.py tests/test_column_edges.py tests/test_three_columns.py tests/test_column_rules.py
```

The [fixture](../tests/test_uneven_columns.py) draws the rows in shuffled order on a 612-point sheet. The second column starts at 267, 325 or 372 points. Five of seven cases failed before the fix. All seven now pass.

| Layout | Verified result in the saved book, EPUB and KEPUB |
| --- | --- |
| Wider right column, wider left column and centered control | Title, 12 left paragraphs, 12 right paragraphs. Four italic lines remain italic. |
| Short heading on the left | Heading between left paragraphs 6 and 7. No interruption on the right. |
| Mid-page heading across both columns at all three widths | Six left paragraphs, six right paragraphs, heading, six more on the left and six more on the right. Four italic lines remain italic. |

Ten additional geometry tests cover the clear gap and nine misleading patterns. The browser test compares the 24 paragraph markers at 1,280 and 360 pixels, visits the first right-column paragraph and checks that neither the saved project nor the source PDF changed.

## Independent column pairs

In cycle 9 the three cases with a second wide heading were preserved as images. Cycle 10 made all three editable. The [Valley News fixture](../tests/test_column_sections.py) exposed a different failure. Its two gutters are near 250 and 365 points on a 624-point sheet. The earlier converter alternated the articles line by line, with all words present and no warning.

The new tests require 24 paragraphs and three headings in order within a single chapter, including a short heading confined to the left. They compare each passage and four italic lines in the saved book and in the EPUB and KEPUB. The browser test uses **Find in book** to visit the start of each column and the intervening heading at desktop and phone widths, with enlarged text on the phone.

The independent *Valley News* example retained 234 editable words. The earlier divided newspaper with its second column at 267 points retained 243. Both produced one chapter. EPUBCheck reported zero errors and warnings on all four files.

For uncertain pages and the explicit whole-sheet setting, the tests compare twelve regions of the saved image against the original PDF. Each download must contain exactly that image in its chapter. A full-width line of ordinary prose is insufficient evidence for a section break.

## Shared introductions and conclusions

The [cycle 11 examples](../tests/test_column_edges.py) place a full-width introduction above two articles, an italic closing sentence below them or both. Previously a single line at either edge could hide the gap. Two asymmetric layouts alternated the articles row by row. The centered layout preserved the whole sheet when the closing line appeared. A large local heading halfway down the left side could also create an extra chapter.

The first run reproduced 16 failures in 17 cases. The revised check looks for wide lines occupying at least 55% of the sheet. It measures a gutter in the remaining text, requires the wide lines to extend into both columns and leaves at least one body font size of vertical space between each edge and the nearest article. A line touching either article or a sentence inside the columns makes the order uncertain.

The tests require the correct order and emphasis in the saved book, EPUB and KEPUB at all three widths. They also check a genuine chapter label. Five uncertain cases exercise an interruption, insufficient space, a sidebar, an uneven start and a link. The [browser comparison](../tests/browser/column-sections.spec.cjs) visits the introduction, each article, the local heading and the conclusion with **Find in book** at two sizes.

## Three parallel articles

In cycle 12, two asymmetric [three-column sheets](../tests/test_three_columns.py) interleaved one pair of articles. The centered sheet and one with staggered starts became images. Ten of the first twelve tests failed.

Each of three groups now needs five substantial body lines, at least four starts in their common vertical span and a clear margin. Both gutters must stay empty for the full height of the articles. An optional wide title must sit above the body. Each article is checked separately. The complete set of sections also has to account for every original line exactly once.

The four clear sheets keep all 27 paragraphs and the three italic passages in the saved book and both formats. The browser check follows the first and last line of each article at desktop and phone widths. The remaining tests check uncertain layouts, links and a simulated error that repeats a line from another column in place of an omitted one. Each fallback must keep the original sheet in both formats.

## Thin printing rules

A publisher may draw a thin line in the gutter or below a headline. In cycle 15, adding either line to the [newspaper example](../tests/test_column_rules.py) put the first sentence on the right before the second sentence on the left. All four unequal layouts interleaved the articles. Both centered controls passed. Ten ambiguous layouts also lost their original appearance.

Iqra first needs two independent groups of native prose that pass the ordinary gutter checks. It can then account for one straight, solid stroke up to 1.5 points thick. A vertical rule must run between the columns, clear of all text, from near their top to near their bottom. A horizontal rule must reach across both columns in the space between the shared headline and the first body line.

Short labels, numbered table or figure captions, extra strokes, boxes, text crossings, diagrams and active links make the order uncertain. Automatic mode retains the sheet in those cases. This check cannot remove a drawing from a three-column page or a page with multiple sections. The separate table and contents checks still run first.

All six clear variants keep the title, 24 paragraphs and four italic lines in order. The 267-point example with a vertical rule retains 235 words. The 372-point example with a line under the headline retains 247. EPUBCheck reported zero errors and warnings for both formats of both examples and for an uncertain diagram preserved as a single sheet. The regression tests compare twelve regions of each preserved sheet with the PDF and check the exact image bytes in each download.
