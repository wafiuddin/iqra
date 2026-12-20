# Try a newer conversion on a saved book

For an existing text or mixed-layout book, open **Conversion → Preview changes**. Save the draft first and leave the conversion settings as saved. To try different settings on a single page, use **Compare PDF → Retry page**.

1. Choose one to eight consecutive PDF pages. Select **Compare pages**.
2. Compare each proposed change with the original page and your saved edition. **Show only passages to review** hides unchanged context on both sides and leaves the PDF visible. [Review labels](CHANGED_BLOCKS.md) identify the affected range. When the number of passages changes, that range can include matching text. Check chapter openings, the order of columns, image captions and footnotes.
3. Select only the groups you want to replace. A group can include several pages when text continues across a page turn or a reference points to a note on another page. On an older book, check the adjacent text before confirming uncertain boundaries.
4. Choose **Apply selected changes**. Iqra checks the new downloads before publishing them. **Undo rebuild** restores the previous edition and consumes the undo point.

A difference can be a deliberate correction you made. Nothing starts selected. Each selected group replaces all saved edits on its pages by default. For a single page with small changes in distinct paragraphs, select it and choose [**Keep saved paragraph**](KEEP_PARAGRAPHS.md) beside each correction to protect. If the option is unavailable and you need to keep an edit, leave that group unchecked and use **Edit chapters**. Back up the book before applying changes if you also want to keep an older undo point.

**Cancel** leaves the edition, previous undo point and downloads intact. Comparisons expire after 15 minutes. Reopen the book and compare again if the saved edition changed in another tab.

## What the comparison covers

Iqra reuses the saved settings, metadata and original PDF. One isolated extraction reads the selected range with up to eight pages of context on either side, bounded by the edition. Context helps identify margins, continued notes and cross-page paragraphs. Only a confirmed connection in the saved or fresh blocks can extend a proposed replacement. A group larger than eight sheets, a manually split page, scattered blocks or a missing page is skipped with an explanation.

The [comparison](../backend/change_preview.py) considers the complete ordered blocks, including literal text, inline styles, note references, contents destinations and image bytes. It ignores generated body IDs. A matching line can still contain an OCR error. A short range may produce different margin and chapter evidence than a full rebuild. Saved chapter names and splits stay in place.

A temporary directory holds the pending replacement blocks and their images. Applying uses the exact reviewed blocks. Only selected images and pages enter the new edition. The saved PDF, book details, custom cover and unrelated pages remain available. An interrupted comparison is removed on startup. Failure during replacement uses the [same recovery procedure as a rebuild](../backend/editions.py).

## API

All routes below start with `/api/books/{id}/preview-changes`.

| Method | Request | Result |
| --- | --- | --- |
| POST | `updated_at`, `start_page`, `end_page` | A single-use token, saved timestamp, changed groups, unchanged pages and skipped groups with reasons. A response with no changes has an empty token. |
| POST `/{token}` | `selected` with the first page of each accepted group, optional `keep` choices and `confirm_boundaries` when needed | The newly published book with one undo point. |
| DELETE `/{token}` | No body | Discards the proposal and returns 204. |

Each changed group has page numbers, a zero-based chapter index, saved blocks, proposed blocks, image thumbnails, conversion notes and any uncertain boundary pages. The response includes review positions and eligible saved indices in `keepable`. Only [verified page and paragraph choices](KEEP_PARAGRAPHS.md) are accepted. A new comparison supersedes the previous range comparison. A single-page retry token and a range comparison token are not interchangeable. Stale or expired choices return 409.

## Regression checks

Run from the repository root with the normal local conversion tools.

```sh
env -u IQRA_DATA_DIR -u FOLIO_DATA_DIR .venv/bin/python -m pytest -q -s \
  tests/test_preview_changes.py tests/test_page_retry.py tests/test_long_books.py tests/test_editions.py
```

The [100-page fixture](../tests/test_preview_changes.py) has a custom cover, a correction in italics with a linked note on page 49 and two reversed paragraphs on page 50. Preview compares pages 49–51. Applying only page 50 restores both paragraphs in order and keeps the other 99 pages intact. The tests inspect the note links and emphasis in both archives. Undo restores the exact previous downloads.

In two local runs, preview took 0.52–0.74 seconds and applying took 4.15–4.29 seconds. Peak sampled staging files measured about 274 KiB during preview and 1.39 MiB during application. The test samples logical file sizes in the temporary edition directories about every 10 ms. It excludes existing files, the final published edition and disk use outside those directories. Sampling can miss a short peak. Recognition-heavy scans and picture books can take longer and use more space.

Older edits can leave stale formatting in a saved block. The comparison shows the saved text whenever the formatting spans no longer reproduce it. For a changed illustration, check **Image description** below both thumbnails. That text can change even when the pixels match.
