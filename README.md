# Iqra · اقرأ

**Convert PDFs to EPUB and KEPUB and keep a personal reading library.** Iqra runs on your computer. Drop in a PDF, let Iqra find the title and author, then compare the result with the original. Save finished books to a folder of your choice and return to your last page from the shelf.

![Iqra library with the PDF converter, reading status, collections and four generated examples](docs/reading-library.png)

- **Convert** selectable text, scanned pages, and illustrated books. Automatic mode reflows text and preserves difficult layouts as images.
- **Review** the chapter list, compare pages, and correct text in the browser. Try the paper, sepia, and night themes.
- **Personalize** the cover, title, author, and reading style. Choose a PDF page, upload an image, or look for a cover online.
- **Export** EPUB, KEPUB, or both. Iqra checks the files and saves your project so you can revise it later.

## Quick start

Use Python 3.9–3.13, Node.js 20.19+ or 22.12+, npm, and curl. From the repository directory, run the setup script once.

```sh
./setup.sh
```

On macOS, double-click `start.command` in Finder or run `./start.command`. On Linux, start the local server with the following command.

```sh
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8787
```

Open [Iqra in your browser](http://127.0.0.1:8787). Choose **Try a sample book** to explore without a PDF. Keep the terminal open while using Iqra and press `Ctrl+C` to stop it.

<details>
<summary>Manual setup and conversion tools</summary>

To choose a specific Python interpreter, replace `python3` in the first command with its path.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python scripts/bootstrap_tools.py --with-validation
npm --prefix frontend ci
npm --prefix frontend run build
```

Setup downloads the dependencies and conversion tools to the project directory. This includes a local Java runtime when needed for validation. After setup, conversion and metadata detection work offline. Online cover searches are optional.

- **PyMuPDF** for PDF extraction, page rendering, and Tesseract OCR integration.
- **Tesseract language packs** for English, Latin-script Malay, Indonesian and Arabic.
- **[Budaya Lab’s Jawi model](https://huggingface.co/budaya-lab/Jawi-OCR-Kraken-v1)** for printed Malay in Arabic script. [Kraken](https://kraken.re/) runs it locally. Setup uses uv to install a separate Python 3.11 environment under `.tools` for Kraken, CPU inference and direct Tesseract line recognition. Allow extra disk space for the model, Python packages and installer cache.
- **[kepubify 4.0.4](https://github.com/pgaskin/kepubify/releases/tag/v4.0.4)** for the actual KEPUB transformation, including its required reading-position spans.
- **[EPUBCheck 5.4.0](https://github.com/w3c/epubcheck/releases/tag/v5.4.0)** for EPUB standards validation, plus structural checks for archive contents, XML, navigation, and internal references.

Without EPUBCheck installed, exports receive structural checks only; the report states which engine ran. Without kepubify, EPUB export remains available and KEPUB export explains the missing tool.

</details>

## Make a book

1. Drop a PDF into the library or choose one of the eight books under **Samples**. **Try a sample book** starts with *The Moonlight Post Office*, a story about a squirrel delivering a letter to the moon.
2. Wait for Iqra to extract the content and prepare both ebook formats. Read a few pages in the preview; title, author, chapters, and ordinary page cleanup are handled automatically.
3. Open **Export book** to choose EPUB, KEPUB, or both formats. The **Download KEPUB** shortcut downloads the KEPUB file directly. Editing remains optional; changed content can be saved and exported again.

While Iqra works, the library cat turns the pages of a book. Use **Pause animation** to keep the illustration still while conversion continues. The percentage tracks the current phase and starts again when export begins. You can go back to the library while a book finishes.

## Convert several PDFs

Select or drop multiple PDFs on the library. Keep the tab open until the uploads finish. **Pause uploads** holds files that are still waiting in the browser. Iqra converts accepted books one at a time and shows progress for each.

- **Cancel** stops one pending import. **Retry** uses the saved PDF after a cancellation, failed import or restart.
- Files rejected before upload finishes stay in this tab only. Choose them again after a reload.
- **Open** a finished book while the rest convert. **Dismiss queue** hides the finished list in this browser and keeps your saved books.

## Choose where ebooks are saved

Go to **Your library → Settings** and choose an existing folder. Select EPUB, KEPUB or both. Iqra can save new books automatically and [copy existing books on request](docs/READING_LIBRARY.md#choose-an-ebook-folder). It keeps earlier files intact. Your editable projects and notebook stay in Iqra.

## Browse your library

- **Read** opens a book in focus mode. **Continue reading** takes you back to your place. Use the arrow beside the moon to minimize the converter and keep more books in view.
- Select the tag beside Read to [organize your books](docs/READING_LIBRARY.md#find-your-next-read) into collections. Filter by **Want to read**, **Reading** or **Finished**.
- Search by title, author, filename or collection. Sort by date, last read, title or author, and switch between covers and a list.
- Tap a heart to save a book to **Favorites**. When at least two books in view are ready, **Surprise me** picks one. Choose **Pick another** to try a different book.
- Open the cover to edit in the studio. The three dots beside its title give you downloads, a manual folder copy and project deletion. Deleting a project keeps separately saved ebook files.
- Open **Samples** to try a story. Iqra creates a local copy the first time you open it. Choosing it again reopens that copy with your saved edits.

The moon button switches the welcome illustration between daylight and moonlight. This browser remembers that choice, your favorites, sort order and view.

## Compare the sample books

![Eight stories, including Arabic, Malay Jawi, a color comic and a right-to-left manga, on the Iqra sample shelf](docs/library-samples.png)

Choose **Samples → Arabic & Jawi** or **Comics & manga**. The first time you open an example, Iqra converts its original PDF locally. On wider screens it opens the first story page beside the PDF. On smaller screens tap **Compare PDF**. Use **Source PDF**, **EPUB** or **KEPUB** above the reader to download the available files. After editing, export again to refresh the downloads.

| Story | What to try |
| --- | --- |
| بستان الغيوم · The Orchard of Clouds | Increase the Arabic text size and follow Zahra’s cloud from right to left. |
| ڤراهو کچيل ميرا · Perahu Kecil Mira | Compare Malay in Jawi script with the printed page. Check the joined letters and dots. |
| Bolt and the Last Star | Zoom into a color panel. The lettering stays with the drawing. |
| The Paper Crane | Tap the left edge or swipe right to turn the page in this monochrome manga with English dialogue. |

![The Paper Crane in the PDF and e-reader comparison](docs/compare-manga.png)

## Review a conversion

For a side-by-side check, the [offline comparison gallery](docs/READING_PROOFS.md) has 11 comparisons from ten example PDFs, each with EPUB and KEPUB downloads. Read the bilingual page, then open **A reader’s notebook** to see two passages from it alongside personal notes. Try the footnote links in **Two numbered footnotes**.

The default **Intelligent balance** setting checks every new import. Iqra compares paragraphs with the lines it extracted. If formatting drops or repeats text, it tries simpler paragraphs and then individual lines. If a page is still missing, Iqra restores its image. Blank pages and removed print marks are listed in **Conversion notes**.

On a saved text or mixed-layout book, try [**Conversion → Preview changes**](docs/PREVIEW_CHANGES.md) first. Compare one to eight pages using your saved settings. Use **Show only passages to review** and [step through each side](docs/CHANGED_BLOCKS.md) to check split or joined paragraphs. Select a group to replace its saved edits. On eligible pages, [**Keep saved paragraph**](docs/KEEP_PARAGRAPHS.md) lets you protect a correction before applying the rest. Leave other groups unchecked. **Undo rebuild** restores the previous edition once.

For an older book, choose **Conversion → Rebuild book** to run the latest checks. Rebuilding replaces chapter and text edits and keeps one undo. Your PDF, saved book details and custom cover stay intact.

Use **Start review** to compare the highest-priority page with the PDF. Each page appears once with all its notes. **Next issue** skips a page without marking it. **Mark reviewed** saves your progress in this browser. Use **Undo review** to go back or **Resume review** to return to the first unresolved page. Open **Conversion notes** to check routine OCR reminders and layout decisions. You can download a valid edition at any time.

Use the [e-reader checklist](docs/DEVICE_CHECKS.md) to create a local test set with the eight examples and an extra footnote story, including source PDFs and both ebook formats.

Text wrapping around a side illustration can continue as one paragraph. Check the reading order in **Compare PDF**, especially with decorative layouts.

In **Compare PDF**, select a page and choose **Retry page**. Compare saved text, the original PDF and a proposed reflow, OCR pass or full-page image. **Replace page** checks fresh downloads and saves one undo point. Cancel keeps the saved book. Joined text and linked notes are reviewed together. For [older books](docs/LONG_BOOKS.md), Iqra checks nearby pages first and asks you to confirm uncertain boundaries.

On weak image-only scans Iqra can try rotation, slight straightening and stronger contrast on temporary copies. Check names, digits and Arabic or Jawi marks in **Compare PDF**. The source stays unchanged.

Choose **Check OCR lines** for a [line-by-line comparison](docs/OCR_REVIEW.md) on a recognized scan. Use **Find other uses** to check a repeated word. Review names and numbers against the PDF, even if both readings agree. With clear [ruled tables](docs/TABLES.md), Iqra keeps the grid together while nearby text resizes.

[**File preview**](docs/FILE_PREVIEW.md) shows a grayscale simulation of the saved EPUB or KEPUB at two screen sizes. Save edits and export before checking changes. It follows the visible half of a split spread. Arrow keys follow the book’s direction. After a page turn or link jump, switching formats or sizes keeps your approximate place. **Return** retraces links. Closing it returns to your original reading position.

**Manage library** shows disk use and lets you [download several books](docs/LIBRARY_TOOLS.md) or [back up one book](docs/PORTABLE.md). Keep the ZIP private. It includes the original PDF without encryption. Restoring creates a separate book.

**Compare PDF → Split spread** appears for landscape sheets in fixed-layout books. Move the divider if the fold is off-center. Preview both sides in reading order before replacing a page. Leave drawings that cross the centre whole, or use **Retry page → Keep the original page image** to rejoin a spread.

## Read and export

![An original page from The Moonlight Post Office beside the paginated e-reader preview](docs/reader.png)

Choose **Focus mode** (the expand icon) to [read across the window](docs/FOCUS.md). The type, notebook, page turns and exact passage stay available. Press Escape or choose **Exit focus** to return to the studio.

The reader turns reflowed pages using buttons, arrow keys, taps at the edges, or swipes. Text size, typeface, margins, line spacing, and paper/sepia/night themes are adjustable. It saves your reading position in this browser and keeps a text anchor when repaginating. Reader controls change the preview. Your e-reader supplies its own reading controls. **Compare PDF** keeps the original source available.

**[Reading notebook](docs/NOTEBOOK.md)** keeps quotations and personal notes with each local project. Select a passage in one paragraph or bookmark your place, including either half of a split manga spread. Return to the passage after changing text size. Use **Download notes** to take a separate EPUB or KEPUB to your e-reader. Normal exports and project backups exclude these private notes. Deleting a book deletes its notebook.

![Reading notebook with a saved passage and separate ebook downloads](docs/notebook.png)

[**Find in book**](docs/FIND.md) searches all draft chapters, including notes and captions. Choose a match to read it or select it in **Edit chapters**. Use **Whole words** to skip partial matches or match case for names. You can search Arabic without vowel marks. Turn on **Match Arabic marks** to distinguish a hamza or a final vowel. Image-only books cannot be searched.

For a repeated OCR error, choose [**Review corrections**](docs/CORRECTIONS.md). Enter the new spelling, check the passages you want and apply them together to your draft. You can undo the batch before closing the dialog.

Use **Conversion → Rebuild book** to extract again from the original PDF. Iqra saves pending edits first and keeps your details and custom cover. A failed rebuild leaves the saved edition intact. **Undo rebuild** restores the preceding chapters, settings, cover and any current downloads. Your place is saved in this browser. Only one prior edition is kept, which can take extra disk space.

**EPUB** is widely supported by e-readers and reading apps. **KEPUB** is for compatible devices. Iqra uses kepubify to produce the `.kepub.epub` file.

Open **Export book** to [compare file sizes and quality](docs/EXPORT_QUALITY.md). **Balanced** is the default. Try **Compact** to save space or **Original quality** to keep the images exactly as saved by Iqra. The dialog shows measured sizes for current downloads and estimates for other choices. You can change the quality without rebuilding the book.

Under **Export book**, [matched content counts](docs/EXPORT_CHECKS.md) show how many saved blocks and illustrations reached each newly checked file. Keep checking OCR against the source. If you choose [an interior illustration as your cover](docs/COVER_CONTENT.md), it also stays in its chapter.

Check your e-reader's supported formats and transfer instructions before sending a book. If the device supports USB transfer, connect it, copy the compatible file into its library, then safely eject the drive. Keep the full `.kepub.epub` extension when transferring KEPUB. Check a few chapters on your device; a desktop preview cannot reproduce every firmware or screen behavior.

## Title, author, and cover suggestions

New imports look for the title, subtitle and author in the PDF metadata and printed pages. Iqra starts with the opening pages and keeps searching when details are missing. It can use local OCR for scanned or outlined text when the selected language data is installed. Each suggestion includes its source, confidence and source page when available. Iqra labels explicit editor and compiler credits and preserves those roles in the ebook metadata when you keep the suggested name. The author field stays empty if Iqra finds no convincing credit.

On [Malay and Indonesian title pages](docs/MULTILINGUAL_CREDITS.md), Iqra looks for *Oleh*, *Ditulis oleh*, *Pengarang* and *Penulis*. A publisher on an opening half-title can be followed by a full title page with the author’s name. Check the suggested credit against its source when more than one person is listed. If *Oleh* could be a first name, [choose the shorter or full credit](docs/BYLINE_CHOICES.md) in **Book details**.

On [Arabic and Jawi pages](docs/RTL_CREDITS.md), Iqra checks printed author labels such as *من تأليف* or *ڤنوليس* and a nearby name. Check the suggested spelling, especially on a scan.

For books already in your library, **Detect from PDF** starts a local background search of the original source. Book details shows the current stage and number of pages checked; you can leave the tab and return while it continues. The result reports how far the search reached and whether it found both fields, reached the end, or stopped early. It does not replace your saved title, author, text, or chapters. Apply the suggestions you want, then save your book details. Reprocessing preserves metadata you have edited.

Very slow scans can stop at a time limit, and OCR can miss unusual lettering or damaged pages. The reported page count makes an incomplete search visible. If the app stops during a search, reopen it and select **Detect from PDF** to try again. You can edit book details while the search runs; rebuilding, exporting, and deleting wait until it finishes.

Online covers are optional and requested explicitly from **Book details → Choose a cover**. Search Open Library, then choose an edition. If a strict query has no matches, Iqra retries the main title without the author automatically. Results can refer to a different edition; a cover suggestion is not proof of an exact edition match. No result or a network failure leaves your existing cover intact.

Only the search fields and cover requests go to [Open Library](https://openlibrary.org/dev/docs/api/search); the PDF and extracted pages are never uploaded. Iqra caches searches and downloaded images, saves the selected cover locally, and embeds it in both EPUB and KEPUB exports. The selection survives reprocessing. You can restore the selected PDF cover page, or no cover when the cover-page setting is empty. Selecting or restoring a cover invalidates older exports; export again to include the new selection.

**Google Images** opens a search in a new browser tab. Save an image you want, then use **Upload cover** to add a JPG, PNG, or WebP image up to 8 MB. Uploaded images stay local, are normalized to JPEG, survive rebuilding, and are included in both ebooks. Source links remain visible for catalog covers.

Google Images receives the title and author in the search link only when you open it. The app does not scrape image results or require a search account for local conversion. Previously saved cover images remain available locally.

## Conversion modes

| Mode | Best for | Behavior |
| --- | --- | --- |
| Automatic | Mixed books and general use | Reflows text; preserves detected difficult pages as images and reports them. |
| Reflow | Novels and mostly text documents | Prioritizes adjustable text, paragraph cleanup, and detected chapters. Complex content may need correction. |
| Preserve every page | Comics, illustrated books, diagrams, or difficult scans | Places rendered page images into the ebook so the page appearance survives. Text in those images cannot resize, search, or use the dictionary. |

Iqra looks for full-page art and panel borders in Automatic mode. Books made entirely of uncaptioned PDF page images use fixed-layout EPUB and KEPUB, with one sheet per screen on compatible readers. The preview lets you zoom and scroll. Mixed books and pages with edited captions use reflowable layout. If Automatic misses a panel, choose **Preserve every page** in Conversion.

**Book details → Page turns** follows the PDF direction for preserved books when available, then the book language. Choose **Right to left** for manga with no direction in the PDF. This setting changes the preview and the next export while keeping text and page order intact.

## Scans and languages

Leave **Conversion → Scans & text recognition → Recognition language** on **Automatic** for most books. New imports use the available English, Malay, Indonesian, Arabic and Jawi models. Iqra reads embedded text first and runs recognition locally when needed.

| Printed text | Recognition language | Book language |
| --- | --- | --- |
| English | English (`eng`) | `en` |
| Malay in Latin script | Malay (`msa`) | `ms` |
| Indonesian | Indonesian (`ind`) | `id` |
| Arabic | Arabic (`ara`) | `ar` |
| Malay in Jawi script | Jawi (Malay) (`jawi`) | `ms-Arab` |

Automatic recognition checks for Arabic script and looks for distinctive Jawi letters and Malay words on each candidate page. Short passages and shared words can be ambiguous. Choose **Jawi (Malay)** or **Arabic** for a known single-language scan if the automatic choice is wrong. For English scans with repeated errors in invisible text, Automatic can reread printed pages, recover chapters from printed contents and remove numbered running headers. This can take several minutes for a long book. If recognition still misses text, try **Retry page** or set **OCR mode** to recognize every page.

**Book language** sets the main reading direction. In English, Malay and Indonesian books, [Arabic and Jawi passages](docs/MIXED_SCRIPTS.md) can read right to left while the book still turns left to right. [Separated multilingual paragraphs](docs/MIXED_PROSE.md) can stay editable on the same page. Iqra checks embedded Arabic-script text against its position on the page before making it editable. Iqra infers `ar` or `ms-Arab` for predominantly Arabic-script books. You can adjust the tag in **Book details**. Turn forward with the left arrow, a tap on the left edge, or a swipe to the right.

Existing projects keep their saved settings and edited metadata. **Apply & rebuild book** recognizes the original PDF again and replaces chapter edits. Undo once to recover the saved edition. For multiple independent versions, import a separate copy.

Fresh setups install all five choices. To update an older installation, run the following command and restart Iqra.

```sh
.venv/bin/python scripts/bootstrap_tools.py --languages eng,msa,ind,ara,jawi
```

Use `--languages eng,msa,ind` for a smaller installation without the Arabic-script runtime. Add other [Tesseract codes](https://github.com/tesseract-ocr/tessdata_fast) such as `chi_sim` or `chi_tra` for additional manual choices.

Check the original PDF for punctuation, diacritics, numbers and similar dotted letters. The Jawi model was trained on historical printed newspapers. Modern typefaces, handwriting, skewed scans and tightly spaced lines may need correction. Automatic layout mode keeps uncertain pages as images, including complex columns and native right-to-left text with unverified glyph order. These pages retain their appearance and cannot reflow. Missing or failed OCR also triggers a warning and image fallback.

## What “book quality” means here

Iqra generates semantic EPUB content with metadata, a cover, a linked contents document, source-page navigation and adjustable type. It preserves emphasis where detected. Printed contents become selectable rows when Iqra can recover their structure. Iqra follows PDF links and unique bookmarks. It can also match a unique heading if the printed number agrees or other headings confirm the same page offset. Uncertain destinations stay as plain text. Recognized indexes keep individual entries and subentry indentation.

Iqra looks for enlarged initials, numbered chapter artwork and bullets drawn beside lists. On English scans with a damaged text layer, it rereads suspicious lines at two sizes and flags uncertain words for comparison. A typo already present in the extracted lines can pass the paragraph check.

When a superscript number uniquely matches a small-print footnote on the page, Iqra moves the note to the end of the chapter. Select the number in the preview and use **Back to text** to return. Both exports include a return link on each matched note. Small corrections preserve nearby formatting and note links. If you change a reference, **Restore block text** brings back the saved paragraph and its links before you save. The text of an unmatched note stays available for review.

Iqra turns clearly labelled sideways photo plates upright and pairs them with editable captions. It can also recover dated entries, chronology labels and hanging bibliography entries. Image descriptions start with a generic page label that you can edit.

For [rotated text](docs/ROTATION.md), Iqra uses the order you see in the PDF when it can verify the direction of every line. For [unequal newspaper columns](docs/COLUMNS.md), it looks for the space between the articles and reads down each side. A wide heading can divide the page into two sections with different margins. Iqra also reads three clearly separated articles down each column. Automatic mode keeps the whole sheet if the order is unclear.

PDFs describe where marks appear on a page. Iqra infers headers, paragraph boundaries, columns, line-end hyphens and chapter headings from that layout. Tables, equations, unpaired footnotes, web links, complex illustrations and scans may need manual review or layout preservation.

No converter can promise a publisher-quality, fully reflowable result for every PDF without editorial review. EPUBCheck verifies format conformance; it does not verify reading order, OCR accuracy, visual quality, or fidelity to the source.

## Storage and limits

- Files and edits live in `.data/books/`, including the source PDF, extracted assets, project JSON, and exports.
- The library survives app restarts. Deleting a book in the app removes its local project files; downloaded copies are separate.
- Uploads are limited to 100 MiB and 1,500 pages. Split larger books before importing.
- Password-protected and encrypted PDFs are rejected. Export an unprotected copy from the authorized source application first.
- Page range and cover selection refer to PDF page numbers, starting from 1.
- Source previews use reduced-resolution images. Preserved export pages use higher-resolution images capped at 1,800 pixels on the longest side; very fine print may need zooming.
- Conversion jobs run locally and can take time for large scans. This is a local desktop-style service, not a multi-user hosted deployment.

Back up `.data/` if you want to preserve your projects. `.venv/`, `.tools/`, and `frontend/node_modules/` can be rebuilt from the setup instructions. Additional configuration: `IQRA_DATA_DIR` changes the project-data location (`FOLIO_DATA_DIR` remains supported for existing setups), `TESSDATA_PREFIX` points to alternative OCR language data, `EPUBCHECK_JAR` selects a validator JAR, and `JAVA_HOME` selects a Java runtime.

## Development and verification

See the [roadmap](docs/ROADMAP.md) for the next milestones and the [device checklist](docs/DEVICE_CHECKS.md) for tests that still need a physical e-reader.

**Working on Iqra with an AI assistant?** Start with the [AI project guide](docs/AI_CONTEXT.md). It covers the conversion pipeline, decisions to preserve, common failure cases and how to test in a separate library. The [roadmap history](docs/ITERATIONS.md) links each plan to changes and test results. The [API and document contract](CONTRACT.md) defines the data shared by the backend and reader.

The palette follows a 60/30/10 visual balance with warm ivory backgrounds, mist-blue panels, and deep blue and apricot accents. Run `node frontend/scripts/audit-palette.mjs` to regenerate [the contrast checks](frontend/palette-audit.json) using the [WCAG relative-luminance formula](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html). The checks include both library skies, the paper, sepia and night reading themes, text, controls and focus indicators.

The [اقرأ logo](frontend/public/iqra-wordmark.svg) uses outlined [Amiri Bold](https://github.com/aliftype/amiri) lettering with custom spacing for the vowel marks. The footer, reader frame, and browser icon use a simpler version for small sizes. The artwork works offline without a font download. To regenerate the SVGs and inline paths, run `.venv/bin/python scripts/build_wordmark.py /path/to/Amiri-Bold.ttf`. The [Amiri license](frontend/public/licenses/amiri-OFL.txt) ships with the app.

The [Noto Naskh Arabic font](frontend/public/fonts/NotoNaskhArabic-Regular.otf) and [its license](frontend/public/licenses/noto-naskh-arabic-OFL.txt) ship with the app and reflowable Arabic-script books. The four new sample covers come from the original PDFs. Run `.venv/bin/python scripts/build_sample_covers.py` after changing the artwork or story titles and rebuild the frontend.

The illustrated book waves once when the library opens. A short shadow marks each page turn without moving the text. Enable **Reduce motion** in your device settings to keep the conversion scene still and turn off other effects and interface transitions. The [page animation](frontend/src/brand/pageTurn.ts) uses a locally bundled Lottie player. All motion stays in the app.

Run the backend and frontend separately for development:

```sh
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8787
```

In a second terminal:

```sh
npm --prefix frontend run dev
```

The frontend development server proxies `/api` to the backend. A production frontend build is served directly by FastAPI at port 8787.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR .venv/bin/python -m pytest -q -rs tests
npm --prefix frontend run build
```

Use [a separate temporary library](docs/AI_CONTEXT.md#browser-tests-in-a-separate-library) for browser checks. The tests create temporary projects on the server they target and write screenshots to `test-results/`. They use Google Chrome on macOS when available. Otherwise install Chromium with `cd frontend && npx playwright install chromium`.

The tests cover text and image retention, running headers, selected page ranges, real raster OCR, image fallbacks, layout-preserving export, protected-PDF rejection, metadata/navigation, escaped edits, missing image failures, EPUBCheck conformance, and actual KEPUB transformation with text preservation. OCR, KEPUB, and EPUBCheck tests explicitly skip when the relevant local tools are absent.

Metadata and cover tests also check printed/OCR title and author suggestions, preservation of edited details, catalog errors and caching, selected cover persistence through rebuilding, exact custom cover inclusion in both exports, and restoring the PDF cover. Browser discovery tests use controlled catalog responses; a separate live Open Library lookup and export check is recorded in the validation report.

Progressive metadata tests use original synthetic PDFs with title/author evidence on page 12 and a missing-author case that must reach the final page. API tests also cover scan progress, interrupted searches, concurrent edits, conflicting jobs, and fresh results after reprocessing. Browser tests check progress after a reload, explicit application, incomplete or failed searches, and the distinction between an author and an editor credit.

See [the validation report](docs/VALIDATION.md) for a real 77-page illustrated-book audit, measured text retention, and remaining editorial limitations.

Third-party tools retain their own licenses. In particular, review [PyMuPDF's AGPL/commercial licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) before redistributing Iqra or operating it as a service.
