# One cover and the complete book

Choosing a map or illustration from inside a PDF for the cover leaves the original illustration at its place in the story. The front cover can use a different resolution. A separately chosen image never removes source artwork.

When the first reading block is the selected PDF cover, the book uses the cover document once. It must be the matching full-page image, have the matching source page and have no caption. Remove only that occurrence. A single sheet remains its own reading page. Keep every subsequent occurrence, even if two blocks refer to the same asset. Spread halves keep their own positions.

For an existing project, open **Export** and generate the books again. The change works from the saved chapters and requires no new import when those chapters contain the illustration. Downloaded files outside Iqra stay unchanged.

## How to reproduce

The [map fixture](../tests/test_cover_content.py) creates a four-page PDF with bookmarks, printed contents and three destinations. Its second page is both a full-page map and the selected PDF cover. The original export passed EPUBCheck but lost the map chapter and its printed link in both formats. The simulator then showed the contents page for source page two.

Compare the complete list of chapter names, the three destinations, original saved image bytes, both archives and the linked grayscale screen. Check [single pages and repeated artwork](../tests/test_illustrated_editions.py) too.

The [Chrome check](../tests/browser/cover-content.spec.cjs) follows the map link in the reader and the two file previews. It checks the dark sea pixels and uses **Return**. Three links originally produced six keyboard stops in reverse order because the renderer returned title and folio separately. Merge touching rectangles only on the same line at the same destination, including its coordinates. Do not merge separate notes simply because they point to the same screen.
