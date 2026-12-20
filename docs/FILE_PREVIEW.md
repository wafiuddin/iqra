# File preview

Open **Reading preview → File preview** after a successful export. Iqra opens the saved EPUB or KEPUB near the current PDF page. Change the screen size or type size to check wrapping. A highlighted link opens its destination. Use the note’s own backlink or **Return** to go back. Close the dialog to continue reading at your original position.

The grayscale image comes from MuPDF in a separate local process. The browser receives a PNG and the positions of internal links. Pagination, fonts and pop-up notes can differ on a physical e-reader. [Device checks](DEVICE_CHECKS.md) remain a separate step.

## Reading positions

- The [screen endpoint](../CONTRACT.md#simulated-file-screens) checks the saved version and available validated downloads. A new preview starts from the PDF page. After you turn or follow a link, changing the format, screen size or text size keeps your section and approximate position within it. A single-screen chapter keeps its previous position for a round trip. Changing layout clears Return because the old screen numbers no longer apply. Previous, Next and link jumps use the displayed file’s screen numbers.
- Keep the source marker inside the first block on a page. MuPDF can ignore a hidden marker or resolve a standalone inline marker to the start of a chapter. Older files with hidden markers fall back to the chapter. Export again to get the new markers.
- Read the numeric label from the navigation document’s page list, including text inside KEPUB spans. Several PDF pages can point to one joined paragraph. For instance, page 5 can lead to the paragraph that starts on page 3 even when page 4 has a separate note. Only use the nearest preceding page if the requested label is absent. A fixed-layout sheet opens at its own spine document. When you open a split spread, the reader passes its visible physical half. Advance to the next sheet only when the file shows the matching opposite half followed by the requested half of that same PDF page. A page number alone still opens the first half.
- Keep the footnote aside as a CSS block. In the long note fixture, MuPDF placed an inline aside’s target at the beginning of the chapter. A valid fragment alone does not prove that the correct words are visible.
- Each screen request starts a renderer that briefly locks the book. File preview queues requests for the open book, skips React StrictMode’s discarded first mount and ignores late results. If you close and reopen the dialog during rendering, the new request waits until the previous renderer releases the lock. Aborting the browser request alone can cause a 409 on reopen.

## Checking a change

Run the focused tests with the local conversion tools installed.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR .venv/bin/python -m pytest -q -rs tests/test_screens.py
```

The long synthetic chapter puts **Beacon** and **Charted** on different screens. The tests locate the visible words independently of the anchor resolver, check both links and compare the shared page against its original screen. They cover EPUB and KEPUB at 360 × 740 and 758 × 1024 with 16 and 22 point type. Separate tests cover older hidden markers, grayscale output, fixed sheets, Arabic text, stale requests and unchanged downloads.

Use the [temporary server instructions](AI_CONTEXT.md) before running the browser checks. The test creates and deletes synthetic projects.

```sh
IQRA_TEST_URL=http://127.0.0.1:5173 npm --prefix frontend run test:browser -- tests/browser/file-preview.spec.cjs
```

At 360 pixels wide, check that each action sends one render request, both note links work, reopening restores the original source page and the project list stays unchanged.

### Keyboard navigation

Printed titles and adjoining folios that share one target take one Tab stop. Enter opens the destination. The overlay sorts rows vertically, using the first strong letter on the screen to order links within a row. Mixed-direction lines can still need visual review. See [the cover and map check](COVER_CONTENT.md).

Use Left and Right to turn in the book’s reading direction. For right-to-left books, Left goes forward. Page Down always advances and Page Up always goes back. When a selector or input has focus its normal keys stay available. Closing the dialog leaves the main reader where it was.

### Returning through linked screens

Follow a title on a printed contents page, then a note. **Return** goes back to the chapter and a second **Return** goes back to contents. Choosing the note’s own return link also removes that jump from the history. Links on the same screen add nothing. The dialog remembers up to 32 previous link screens until it closes or you change the layout. Page turns do not add a jump.
