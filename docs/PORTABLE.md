# Moving or backing up a book

1. Save your edits and wait for conversion to finish.
2. Open **Manage library → Storage & backups**. Choose **Back up** beside the book.
3. Keep the downloaded `.iqra.zip` intact. Copy it to the destination device if needed.
4. In the destination library, choose **Restore backup** on the same tab and select the file.

Each restore makes a **new book**, even in the original library. Open the copy and check the cover, a chapter you edited and the downloads before removing the original.

The ZIP is **unencrypted**. Anyone with the file can read the original PDF, including pages outside your selected range, as well as your edits and the previous edition. Store it somewhere private. Use **Download ebooks** when you only need the reading copies.

## What travels with the book

- The complete original PDF, saved title and author, conversion settings, chapter order, text, formatting, images, source page previews and conversion notes.
- The selected cover and the PDF cover when available. A cover chosen online becomes a local custom cover. Restoring needs no cover search.
- One previous edition when the original has an undo point. After restoring, undo affects only the new copy.

Iqra rebuilds EPUB and, when `kepubify` is installed, KEPUB from the saved chapters for each edition. It does not run OCR again. Browser preferences, favorites, reading position, review decisions, unsaved edits, export files and conversion logs stay behind.

## Limits and recovery

- A backup can be up to 512 MiB, including both editions. The original PDF can be up to 100 MiB and 1,500 pages. Each other file can be up to 32 MiB. Images must be single-frame JPEG or PNG up to 20 megapixels.
- Leave space for both the archive and the new book with its generated downloads. If restore fails, check available storage and try a fresh backup from the original library. Avoid unzipping and repacking the file.
- If a source file or required image is missing, keep the original library intact. Reprocessing can replace manual edits.

## Format and verification

`GET /api/books/{book_id}/backup` returns one ZIP for a ready book. `POST /api/restore` takes a multipart `file` and returns the new book with HTTP 201. An invalid backup upload returns HTTP 400. A book that cannot be backed up returns HTTP 409.

Version 1 uses a single uncompressed ZIP with at most 12,000 members. It contains `manifest.json`, `source.pdf`, `current/edition.json` and the assets required by that edition. The optional `previous/` directory follows the same layout as `current/`.

[The importer](../backend/portable.py) bounds archive size and entry count, checks the PDF in a separate process and validates edition data, page ranges and image content. It derives the required filenames from validated data and rejects missing or unexpected members, duplicate names, links and encrypted or compressed entries. It assigns fresh IDs and rebuilds downloads in a temporary directory outside the library. Publication happens only after every edition succeeds. Startup cleanup removes abandoned temporary files under the library lock.

Run the isolated checks with `.venv/bin/python -m pytest -q tests/test_portable.py`. They cover a Jawi book with a custom cover and edited undo point, a transfer to another library, invalid archives, interrupted export, ID collisions and cleanup.
