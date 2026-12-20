# Iqra implementation contract

Local Python FastAPI backend, React + TypeScript + Vite frontend. Private disk storage in `.data/books/{id}`. No cloud calls for conversion.

## Document JSON

Book: `{id, filename, status, stage, progress, created_at, updated_at, metadata, settings, stats, warnings, chapters, exports, validation, error?, metadata_detection?, metadata_edited?, cover?, sample?, page_progression?, extraction_revision?, source_spans?, previous_edition?, batch_id?, batch_status?}`.
status: `queued | processing | ready | exporting | error`.
metadata: `{title, author, language, description}`.
settings defaults: `{mode:'auto', remove_headers:true, dehyphenate:true, detect_chapters:true, include_images:true, ocr:'auto', ocr_language:'auto', start_page:1, end_page:null, cover_page:1, page_direction:'auto', paragraph_spacing:'indented', font_family:'serif', alignment:'justify', line_height:1.55}`.
mode: `auto | reflow | facsimile`. ocr: `auto | always | off`.

`ocr_language` selects the models for body and metadata recognition. The default `auto` uses the installed subset of `eng+msa+ind+ara+jawi` in that order. `ara` selects Arabic. `jawi` selects the separate Kraken model for Malay in Arabic script. Only Tesseract codes are passed to PyMuPDF. Automatic selection uses script evidence and Jawi letters or words to choose a line recognizer. An explicit code or combination such as `msa`, `ind` or `msa+eng` retains the requested order and requires every selected pack. Unavailable recognition preserves unreadable pages as images with a warning. The separate `metadata.language` field describes the ebook language.

Predominantly Arabic-script editions can infer `ar` or `ms-Arab`. A BCP 47 script subtag takes precedence over language defaults for preview and export direction. Right-to-left editions default to RTL page progression. The legacy `left` alignment value means reading start for these editions. Keep Unicode in logical order. Automatic layout validates native rows against Unicode mappings and glyph geometry. It preserves ambiguous order and uncertain OCR as images.

`settings.export_quality` accepts `compact`, `balanced` (default for new exports) or `original`. This packaging choice travels with the saved settings. Older downloads without the field used the original assets. Changing the preset needs only an export. Arabic and Jawi publications keep a complete font on Original and use a local subset on the other presets if the required glyphs and layout tables can be retained. A notebook uses its own passages and comments to select its glyphs.

All presets preserve the PDF, saved project images, chapter content and image dimensions. Eligible JPEGs can use checked smaller encodings in Balanced and Compact. Compact can also optimize a cover generated from a PDF. User-selected external artwork, split halves and table images retain their saved bytes. Identical eligible image files can share one package member while each reading occurrence keeps its own position, caption and description. Split halves keep individual addresses so File preview can locate each side.

`settings.page_direction` accepts `auto` (default for legacy projects), `ltr` or `rtl`. The override changes page turns in the reader and the exported spine independently of text language. Saving this setting invalidates downloads without reprocessing. In automatic mode use the optional extracted `Book.page_progression` (`rtl` or `ltr` from PDF viewer preferences for preserved sheets, otherwise null or absent), then the language. Keep source order.

A book with at least one block and exclusively uncaptioned full-page images (`page-{source_page}.jpg`) or their approved PNG spread halves uses a page reader and EPUB 3 pre-paginated layout with spreads disabled. Each sheet has a separate XHTML viewport matching its image dimensions. Reuse a leading PDF cover exactly once. Keep mixed blocks, captions and other image types reflowable. KEPUB retains the same page order and dimensions.

stats: `{pages, total_pages, words, chapters, images, ocr_pages, preserved_pages, blank_pages?}`. pages counts selected pages; total_pages counts the original PDF pages. blank_pages counts omitted pages containing no reading content. Source-page controls use the selected absolute page range.
warnings: `[{code, message, pages:number[], severity:'info'|'warning'}]`.
chapters: `[{id, title, source_page, blocks:Block[]}]`.
Block: `{id, type:'paragraph'|'heading'|'image'|'quote'|'list-item'|'toc-entry'|'index-entry'|'footnote', text, source_page, source_end_page?, level?, page_label?, target_page?, src?, alt?, image_role?, runs?:[{text,bold?,italic?,superscript?,note_id?}]}`.

- Chapter IDs are unique within a book. Block IDs are unique across all chapters. Page numbers are absolute and 1-based. Heading and indentation levels range from 1 to 6.
- Store plain text. Preview and EPUB use formatted runs only when their concatenated text equals the block text. Studio edits keep valid runs outside the changed range. Editing the reference marker itself removes its link and displays a warning.
- An image requires an asset basename in `src`. Its `text` is an optional visible caption and `alt` is the image description. Only images can have an `image_role`. A `publisher-mark` is a compact logo. A `chapter-mark` is a small graphic directly above its heading. The reader and both exports keep these compact.
- A contents entry keeps the printed folio in `page_label`. Extraction can set `target_page` from a PDF link, an unambiguous outline match or a unique heading confirmed by printed numbering. Preview and export link only to pages represented in the book. Index entries use `level` for indentation and retain the printed references as text.
- A superscript run can carry `note_id` matching a `footnote` block ID, for example `note-12-3` for note 3 on PDF page 12. Each numeric part has 1–4 digits. An unambiguous asterisk on a recovered scan keeps its visible `*` and uses zero as the final numeric part, for example `note-12-0`. Extraction appends matched notes to the chapter and keeps their original `source_page`. A link requires one matching superscript reference in the same chapter. Missing or ambiguous pairs keep their text without a broken link.

exports: `{epub?:string, kepub?:string}` download URLs.
validation: `{status:'not_run'|'passed'|'failed', engine:string, messages:string[]}`.

## Extraction module (backend/extract.py)

`extract_document(pdf_path: str, assets_dir: str, settings: dict, progress_path: str | None = None, source_name: str | None = None, *, known_metadata=None) -> dict` returns `{metadata, metadata_detection, source_spans, page_progression, stats, warnings, chapters}`. A page retry passes known metadata to avoid searching the entire document. Only the replacement content and its page warnings are merged.
Write `cover.jpg` to assets for settings.cover_page (if set) and `source-{page}.jpg` source previews. OCR models live in `.tools/tessdata` by default. `TESSDATA_PREFIX` may override the location. Jawi requires `jawi.mlmodel` and the isolated `.tools/kraken/bin/python` runtime. Arabic uses that runtime for direct logical line recognition when available. Write progress JSON `{progress:int,stage:str}` atomically to progress_path when given. Reject encrypted/password PDFs clearly; do not remove protections. Maximum PDF page count 1500. Render image fallbacks capped at 1800px longest side. Use UUID/string-safe IDs. Metadata title may fall back to filename stem. Errors raise ValueError with a useful message. Can use PyMuPDF (import pymupdf or fitz), Pillow, stdlib.

## API

- GET /api/health => `{status:'ok', app:'Iqra', kepubify:bool, ocr:bool, ocr_languages:string[], ocr_auto_languages:string[], epubcheck:bool}`
- GET /api/books => Book[] (chapters omitted for list)
- POST /api/books multipart `file` PDF, optional `settings` JSON => Book (202), extraction and automatic export start
- POST /api/demo => Book (202). The optional query parameter `sample` accepts `moon` (default), `tide`, `cloud`, `garden`, `arabic`, `jawi`, `comic` or `manga`. Each request creates a new original PDF and starts extraction and automatic export. Unknown values return 422 without creating a project.
- GET /api/books/{id} => full Book; poll while queued/processing/exporting
- PUT /api/books/{id} JSON `{metadata?,settings?,chapters?}` => Book, saves edits; invalidates exports
- POST /api/books/{id}/reprocess JSON `{settings: {...}}` => Book (202); replaces extracted chapters, retains edited metadata and custom cover, regenerates downloads automatically
- GET /api/books/{id}/export-sizes?updated_at=… => `{quality,current,estimates}` in bytes for a saved book. `current` contains measured sizes for available downloads only. `quality` identifies those downloads or the saved default, with legacy downloads treated as `original`. `estimates` maps each preset to `{epub,kepub}` and uses actual sizes where available. Send the optional version as an encoded query value. A busy book, stale version or missing image returns 409. An unprocessed book returns 400 and a full estimate queue returns 503. Estimation leaves the edition and downloads untouched.
- POST /api/books/{id}/export JSON `{format:'epub'|'kepub'|'both',quality?:'compact'|'balanced'|'original'}` => Book (202). Omitting quality reuses the saved choice. The response includes new downloads when the job finishes.
- DELETE /api/books/{id} => 204; reject busy books
- GET /api/books/{id}/assets/{filename} => image asset
- GET /api/books/{id}/source => PDF
- GET /api/books/{id}/download/{format} => attachment

Imports, demo creation, and reprocessing transition through extraction to `exporting` before becoming `ready`. Automatic export prepares EPUB and KEPUB when kepubify is installed, or EPUB alone otherwise. The result includes fresh download URLs and validation. Saving edits or changing a cover invalidates existing downloads; those actions do not automatically regenerate them. The explicit export endpoint saves the next edition.

Errors use `{detail:string}`. PDF upload limit 100 MiB. Frontend /api proxy to localhost:8787. Production FastAPI serves frontend/dist. Bind loopback only.

Iqra uses an Arabic-only اقرأ SVG logo, serif headings, and responsive layouts with ivory, mist blue, deep blue, and apricot. Use “e-reader” in device instructions and label downloads by format (EPUB or KEPUB).

## Library

Generated projects include `Book.sample` in both the list and detail responses. The library reopens a matching project unless its status is `error`. It never infers sample identity from a filename or title. Uploaded PDFs and older projects can omit this field. Browsing Samples creates no projects. The sample preview links to the source and current exports. The four newer examples open on the first interior page and start in comparison mode on wide screens. Saved samples resume the last reading position.

The browser stores dismissed batch IDs in `iqra-dismissed-imports`. It stores favorites by book ID and remembers the view, order and welcome illustration in `iqra-favorites`, `iqra-shelf-view`, `iqra-shelf-sort` and `iqra-night-sky` in local storage. These preferences do not modify book files or exports.

### Reading shelves

The library list can include `shelf: {revision, status, collections}`. POST and export responses do not require this field. `PUT /api/books/{id}/shelf` accepts that object and returns it with a new revision. Send an empty revision for the first change. Conflicting writes return 409. Status is `auto`, `want`, `reading` or `finished`. A book can belong to up to 24 collections. Names are normalized to NFC, whitespace is collapsed and empty or over-60-character names are rejected. Repeated names are matched without case distinctions. The private `shelf.json` stays in the project through a rebuild or undo. Saving it changes neither `book.json` nor export URLs.

The browser stores the compact converter preference in `iqra-compact-converter` and a last reading hint in `iqra-activity-{id}` as `{at, page, revision}` with epoch milliseconds, an absolute source page and the extraction revision. A missing status acts like `auto`. A valid local hint places an automatic book in Reading. Explicit choices override that grouping. Exact navigation still uses the original reader anchor. Local hints contain no passage text.

### Optional ebook folder

- `GET /api/library/folder` returns `{path, auto, format, revision, available, chooser}`. An empty path means disconnected. The folder choice is private to this library in `ebook-folder.json` beside the books directory. Keep paths out of books, logs and archives.
- `POST /api/library/folder/choose` opens the local macOS picker when supported. The result is `{path: string | null}`. Cancel returns null. Selecting a folder alone never saves it.
- `PUT /api/library/folder` accepts `{path, auto, format, revision}` and returns the updated settings. The path must be an existing, writable directory outside project data. Absolute paths and `~/` are supported. Send the last revision for stale-write protection. Use an empty path to disconnect. Formats are `epub`, `kepub` and `both`.
- `POST /api/books/{id}/save-copy` accepts `{updated_at, revision}` for the book and folder respectively. It returns `{files: {epub?: basename, kepub?: basename}}` for validated downloads in the selected formats. A stale version, busy project, unavailable folder or no matching download returns 409. The client submits existing books individually from the list confirmed by the reader.
- For an automatic copy, capture the folder revision when accepting the job. Recheck before writing. Exclude generated samples, temporary comparisons, restoration, undo and notebook exports. Copy committed results of new conversions, re-exports, rebuilds and applied page corrections. Reuse identical files and number collisions. Keep both the saved edition and previous copies if delivery fails.
- While saving, a completed worker job may briefly report `exporting` with progress 99. For the current server session, a book response may contain `folder_copy: {revision, files?, error?}` for the same saved version. Only show success for the matching folder revision. Folder failures leave the validated downloads usable.

## Metadata and cover discovery additions

`Book.metadata_detection` is optional on older projects and contains `{title:DetectedField,author:DetectedField,search?:MetadataSearch}`. `DetectedField` is `{value:string,source:'pdf_metadata'|'page_text'|'ocr'|'filename'|'none',confidence:'high'|'medium'|'low',page?:number,evidence?:string,role?:'editor'|'compiler',ambiguous_name?:true}`. For an ambiguous byline the author’s `evidence` is the full printed alternative and `value` is the shorter interpretation. Confidence refers to detecting a byline. The UI identifies explicit editor and compiler credits. EPUB metadata uses `edt` or `com` when the saved name matches the detected credit, otherwise `aut` for a nonempty creator. Initial import applies detected values automatically. Saving metadata sets `metadata_edited` so reprocessing preserves the saved fields. Leave the author empty when evidence is insufficient.

`MetadataSearch` is `{pages_scanned:number,total_pages:number,complete:boolean,stop_reason:'found'|'end'|'budget',message?:string}`. Detection continues through later pages until credible details are found, the document ends, or the 180-second processing budget is reached. It uses local OCR when enabled and needed, including outlined text with readable marginal text.

`MetadataScan` is `{status:'idle'|'queued'|'processing'|'ready'|'error',stage:string,progress:number,pages_scanned:number,total_pages:number,result?:MetadataDetection,error?:string}`. Scan state is durable in `metadata-scan.json`, progress in `metadata-scan-progress.json`. Interrupted scans are marked as errors on restart. Scanning allows ordinary edits and preserves metadata, chapters, settings, and exports. Deletion, reprocessing, and exporting return 409 while a scan is active.

`Book.cover` (optional on legacy books): `{source:'pdf'|'openlibrary'|'upload'|'none',page?:number,cover_id?:number,candidate_id?:string,filename?:string,title?:string,author?:string,source_url?:string}`. `cover_id` is an Open Library numeric ID; new `candidate_id` values are `openlibrary:{cover_id}`. Uploaded covers have a sanitized filename. Selected pixels are served from `assets/cover.jpg`; custom covers are also retained as `custom-cover.jpg`, with the PDF cover backed up separately. Catalog and uploaded covers survive reprocessing even when `settings.cover_page` is null. Legacy `source:'google'` and its old candidate ID remain readable solely to reuse existing local pixels; no new requests or selections for that provider are supported. PDF originals remain unchanged.

- POST `/api/books/{id}/metadata-scan` => `MetadataScan` (202). Starts an isolated background scan or returns the active scan. Does not change the main book status.
- GET `/api/books/{id}/metadata-scan` => `MetadataScan`. Returns `idle` when no scan exists. Frontend polls active scans and resumes polling when the tab reopens.
- POST `/api/books/{id}/detect-metadata` => `MetadataDetection`. Synchronous compatibility endpoint using the same detector. Returns suggestions without changing saved metadata/chapters. Frontend applies suggested values to draft when requested and saves normally.
- POST `/api/books/{id}/cover-search` JSON `{title:string,author?:string}` => `{provider:'Open Library',candidates:CoverCandidate[],message?:string}`. Explicit user action only; opening the picker makes no catalog request. Zero results trigger a retry using the main title before `:` without the author; network/provider errors return the normal API error response and are not retried this way. Only query text and fixed catalog parameters are sent; no PDF content is uploaded. Identical successful queries are cached per book for six hours. Search cache version 3 rejects older caches so removed-provider results cannot be returned or selected; this does not delete saved cover pixels.
- GET `/api/books/{id}/cover-candidates/{candidate_id}` => JPEG preview. URL-encode the candidate ID, for example `openlibrary%3A42`. Numeric Open Library IDs remain accepted. Only candidates in this book's current version-3 search cache can be fetched.
- POST `/api/books/{id}/cover` JSON `{candidate_id:string}` or legacy `{cover_id:number}` => full updated Book. Supply exactly one ID. Downloads the selected cover, saves locally, and invalidates exports. Saved metadata, chapters, and settings stay unchanged.
- POST `/api/books/{id}/cover/upload` multipart `file` => full updated Book. Accepts JPG, PNG, or WebP up to 8 MiB. Validates actual image content and dimensions, applies orientation, flattens transparency onto white, and stores an RGB JPEG capped at 1800 × 2400 pixels. Upload is local, preserves metadata/chapters/settings, and invalidates exports. No external image URL import is accepted.
- POST `/api/books/{id}/cover/reset` => full updated Book. Restore selected PDF page (or no cover if cover_page is null), invalidate exports.

`CoverCandidate` is `{candidate_id:string,source:'openlibrary',provider:'Open Library',cover_id:number,title:string,author:string,year:number|null,source_url:string,thumbnail_url:string}`. Thumbnails use local API paths. Source links point to Open Library work records. A response message explains a broader fallback query or no matches.

Catalog image requests use fixed Open Library HTTPS endpoints with validated IDs and restricted redirects. Images are bounded to 8 MiB and 24 million pixels before normalization. The **Google Images** button opens an encoded title/author search in a new tab; it does not scrape image results. Users can save an image and add it through the local upload endpoint. No Google catalog API or API-key configuration is used.

Cover selection/upload/reset must preserve unsaved draft metadata, typography, and chapter edits in the UI (merge only cover+updated_at+exports+validation+error into matching book state). Detect-metadata must not overwrite edited title/author without an explicit apply action. Searches show loading, no-results, and network failures; the editable query defaults to the current draft title/author. Privacy copy distinguishes local PDF conversion and image upload from optional catalog lookups and external Google Images navigation.

## Page review

A successful extraction assigns a new `Book.extraction_revision`. Older projects default to `legacy`. Saves and exports retain the revision. `iqra-review-{id}-{revision}` stores reviewed absolute PDF page numbers in the browser. Reviewing never changes the book or its downloads.

## Rebuild recovery

`POST /api/books/{id}/undo-rebuild` consumes `previous_edition` and returns the restored book. A rebuild publishes a fresh `extraction_revision` only after staging and checking the requested formats. Busy books and missing undo points return 409. The original PDF never moves. The snapshot may have no valid downloads after edits.

## Illustrated prose

Matching line spacing and a full text measure can continue a paragraph alongside a left or right illustration. This only applies to ordinary native text in a single column.

## Retry a PDF page

`POST /api/books/{id}/page-retry` takes `page`, `updated_at`, `mode` (`reflow`, `ocr`, `facsimile`, `split`) and optional `ocr_language`. Returns the exact proposed blocks, images, affected `pages`, warnings and a single-use `token`. POST or DELETE on `/api/books/{id}/page-retry/{token}` applies or cancels. Changed books reject stale previews with 409. Each new preview supersedes the previous one for this book.

## Page coverage

For ordinary prose, compare the formatted result with accepted source lines. Report restored line order as `order_recovered` and simpler formatting as `text_recovered`. If both paragraph candidates fail, preserve the individual lines and report `text_review`. Before finalizing chapters, reconcile selected pages with source spans and `blank_pages_omitted`. Restore an unrepresented sheet as a page image and report `page_recovered`. Automatic mode can add an informational `quality_checked` summary alongside existing notes. This check does not certify the accuracy of the extracted words.

## Difficult scans

Automatic OCR may reread an English scan with a damaged invisible text layer. An accepted replacement emits `scan_layer_replaced` and `ocr_review`. In automatic layout, `scan_layout` indicates original sheets kept for artwork, display type or uncertain recognition. Confirmed blank scans count toward `blank_pages` when cleanup is enabled. Their source previews remain available.

On eligible English replacements, unresolved suspect words emit `scan_text_review` with the affected PDF pages. Routine OCR reminders remain separate.

An accepted OCR correction adds the informational `ocr_cleanup` note alongside `ocr_review`. At most two additional orientation trials run on eligible image-only pages. Extraction uses upright layout coordinates and original PDF coordinates for artwork checks.

## Comic and manga spreads

Page retry also accepts `mode: split` for one landscape sheet of a fixed-layout edition other than its selected PDF cover. Optional `split_percent` is an integer from 1 to 99, measured from the physical left edge and defaulting to 50. Changing it invalidates the displayed proposal. Both PNG halves retain the same `source_page`. PDF page count stays constant while image and reading screen counts increase by one.

## Multi-book import

Add `?batch_id={uuid}` to each `POST /api/books` in a group. The list and detail include `batch_id`, `batch_status` (`pending`, `complete`, `failed` or `cancelled`), `stage`, `progress` and normal book status. A rejected file creates no project. `POST /api/books/{id}/cancel` stops one pending import. `POST /api/books/{id}/retry` returns 202 for an incomplete failed or cancelled job with its input on disk. An interrupted import becomes retryable on restart. A completed extraction can still have an export error. Inspect `error`, `validation` and `exports` before offering downloads.

## Older editions

A page preview may return `reconstructed` and `uncertain_pages`. Recovery reads a bounded range into a temporary workspace. Only an explicit `confirm_boundaries=true` query on the replacement request accepts an uncertain comparison. A failed or cancelled preview leaves the previous edition and exports untouched. An isolated replacement carries forward matching review evidence on unrelated pages in the same browser.

## Simulated file screens

`POST /api/books/{id}/screen` accepts the exact saved `version` (updated_at), `format` (epub or kepub), `source` PDF page, optional physical spread `side` (left or right), optional 1-based `screen` overriding the source and side, `size` (compact or large) and `enlarged`. The result includes the grayscale data URL, current and total screens, normalized boxes for internal links and a position. Send the optional `position` back when changing layouts. Its `remaining` counts spine sections from the end including this section and `progress` runs from 0 to 1 across its screens. An explicit screen takes priority. An unavailable section falls back to the source. No HTML from a publication runs in the browser. Only current validated downloads are eligible.

## OCR line comparison

`POST /api/books/{id}/line-review` accepts a selected OCR page and saved `updated_at`. It returns source crops, aligned passages and alternate readings. Only one unambiguous saved occurrence is editable. Applying selected corrections changes the browser draft. Saving still runs normal validation and invalidates prior downloads.

In OCR line review, `retry` may contain a corroborated Arabic reading from up to three resampled versions of a line. The associated reason is `Check the final hamza`. This is an opt-in suggestion. No extra content field or stored automatic change is required.

## Library tools

- `GET /api/library/usage` returns `{books:[{id,source,current,undo,total}],total}` measured in bytes on demand. Totals can change during conversion.
- `POST /api/library/download` accepts `{ids,format}` with 1–200 IDs and `epub` or `kepub`. One ZIP contains current validated ready files. Duplicate IDs collapse. Busy or incomplete editions are omitted. An empty result returns 409.
- `GET /api/books/{id}/backup` creates an unencrypted Iqra ZIP with the PDF, saved edition and available undo point. `POST /api/restore` takes one multipart `file` up to 512 MiB and returns a new book with status code 201 after regenerating exports. See [the backup format](docs/PORTABLE.md).

## Verified content

New export reports can include `validation.content` keyed by checked format. Each result contains integer `blocks` and `images` counts as defined in [the content check](docs/EXPORT_CHECKS.md). Older results have no such guarantee. An absent or stale download cannot inherit a match. On failed direct KEPUB conversion the already checked EPUB can stay available. The overall report is failed.

## Preview saved page ranges

[Preview changes](docs/PREVIEW_CHANGES.md#api) uses a saved revision, one to eight consecutive pages and a single-use comparison token. The response contains changed groups, unchanged pages and explained skips. Each group includes [zero-based review positions](docs/CHANGED_BLOCKS.md) for the saved and proposed sides. Only explicitly selected groups are published after checks. For eligible groups, `keepable` lists saved paragraph positions. An optional [`keep` list](docs/KEEP_PARAGRAPHS.md) sends a page and zero-based indices. The server rechecks them against the saved book and staged proposal. A failed or expired token requires a fresh comparison. This operation keeps one undo point.

## Personal reading notebook

`GET /api/books/{id}/notebook` returns `{revision,entries}` for the saved book. The reader sends `updated_at` in the query to reject a stale tab. An absent notebook starts at revision zero without writing to disk. Each successful mutation returns the current view and increments the notebook revision. Mutations require an idle project and the exact saved book's `updated_at` and notebook `revision` in the JSON body. Conflicts return 409.

- `POST` to the same URL adds `{kind,chapter_id,block_id,start,quote?,note?}`. A `passage` must equal the original substring starting at the UTF-16 offset. A `bookmark` has no quotation. The server derives title, page range and spread half from the saved block. Duplicate positions with the same kind and quote are rejected.
- `PUT /api/books/{id}/notebook/{entry_id}` accepts the versions and the replacement `note`. Send an empty string to clear the comment. `DELETE` uses the same URL with just the versions.
- Each entry includes a permanent `id`, the original position fields, `chapter_title`, `page`, `end_page`, `side`, `quote` and `note`. Its computed `target` is either `{chapterId,blockId,start}` or null. [Relinking and limits](docs/NOTEBOOK.md) apply independently of the book's editor, validation, backup and export state.

The server writes `notebook.json` atomically in the project directory. The file is outside both the active and previous edition swaps. Project deletion removes it.

`POST /api/books/{id}/notebook/download/{format}` takes the same two versions. The format is `epub` or `kepub`. A nonempty snapshot produces a separate binary attachment with a fresh publication ID, chapter navigation and PDF references. Only one notebook is packaged at once. A stale snapshot, busy writer or empty notebook returns 409. Failed validation returns 422. Rendering happens in a temporary folder outside the book and releases the project lock. The original validation, exports and notebook revision are unchanged.
