# Rotated PDF text

A page can look upright even though the PDF draws each line sideways or upside down. The viewer applies a page rotation when it displays the sheet. Sorting the original coordinates of a half-turn page used to reverse the paragraphs without a warning. Matching quarter turns could turn selectable prose into one large image.

## Reading order

[Native extraction](../backend/extract.py) checks the direction of every text line after the page rotation. When all lines point horizontally to the right, it maps their boxes into the viewer's coordinate system before grouping fragments, detecting margins or ordering paragraphs. The same transform applies when recovering spaces in tracked lettering. The original PDF and its crop box stay intact.

- A rotation flag alone is insufficient. If the PDF already draws ordinary horizontal lines, keep their native reading order.
- Only use the transform on native text without artwork, annotations, form fields or links. Exclude vertical writing, mixed directions and right-to-left scripts. Scans and forced OCR follow their own paths.
- In automatic mode, keep the complete displayed sheet for unresolved rotated prose. A box measured before rotation can crop out visible paragraphs after rotation, so retain the margins in this fallback. A visible link still needs review because the sheet image cannot reproduce its target.
- **Preserve every page** keeps the original layout. **Reflow the text** still allows a reader to request editable text on an uncertain page. Check paragraph order against the source when a layout warning appears.

## Regression evidence

Run `.venv/bin/python -m pytest -q tests/test_rotated_prose.py`. The [generated fixture](../tests/test_rotated_prose.py) draws six paragraphs in shuffled order with one italic line. Its display order is independent of the PDF drawing order.

The initial 21 cases exposed 11 failures. Three more linked pages with marginal page numbers reproduced unsafe cropping at 90°, 180° and 270°. **All 24 cases passed** after the fixes.

- Clean pages retained all six paragraphs and the emphasis in display order, with and without an offset crop box.
- Artwork, links, mixed directions, annotations and form controls exercised the whole-page fallback. The tests compare twelve image regions with a fresh rendering of the PDF and check that the source bytes stay identical.
- A cropped half-turn book retained the exact paragraph order and italic line in both EPUB and KEPUB. Both passed structural checks. Physical device rendering remains unverified.

Keep the existing two-argument native line reader. Detect images inside the rotation check after the fast exit for unrotated pages. This preserves the source coverage tests that simulate missing lines. The combined rotation and coverage run passed 38 cases.
