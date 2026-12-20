# Retry a page in an older edition

Choose **Compare PDF → Retry page → Preview change**. The original PDF, saved edition and proposed change appear together. A preview leaves the book, downloads and undo point intact.

An older import may record where a paragraph starts without recording where it ends. Iqra checks the nearby source pages with the saved conversion settings. If the new reading differs from the saved text, compare the first and last sentences. Check the adjoining page shown in the dialog too. It stays unchanged when it falls outside the proposed replacement.

Confirm only if the proposed pages contain the complete paragraph and its notes. Otherwise choose **Cancel** and use **Edit chapters**. Replacing pages can remove manual edits on those pages. It also replaces the previous undo point. **Undo rebuild** returns to the saved edition immediately before replacement.

## Safeguards for future changes

- Keep the boundary check separate from the proposed conversion. Run the original settings against at most eight neighbouring sheets on each side of the selected page, clipped to the saved range. Supply known metadata. Discard the temporary reading after comparison.
- Use source joins, saved spans and paired note references to find the entire affected group. Reject groups longer than eight pages, groups crossing chapters and scattered blocks. Never mark an entire older edition as mapped after checking one small range.
- Compare the saved row types, text and image references against the temporary reading. Differences in or immediately beside the selected group require explicit confirmation in the dialog and on the apply request. OCR and changes to layout recognition can cause differences even without manual edits.
- Keep the previous revision’s review list available for undo. After a successful page retry in this browser, copy reviewed pages only when their blocks, chapter IDs and page notes still agree. Reopen every replaced page that has review notes. A full rebuild starts a fresh list.

## Checks

`tests/test_long_books.py` converts 100 original PDF pages and simulates an older save. The replacement on page 50 reads pages 42–58 for evidence. Page 49 keeps a saved italic correction, a note and its return link. Both exports retain the change and undo restores the original downloads byte for byte. A later preview on page 80 includes the joined paragraph from page 79. An unconfirmed request and a nine-page join are rejected.

`tests/browser/long-books.spec.cjs` uses a synthetic book and mocked API responses to check the confirmation, 99 retained page decisions, note navigation and restoration of the prior reading position and all 100 decisions. Run it with the existing retry, review and edition tests using the [separate test library](AI_CONTEXT.md#browser-tests-in-a-separate-library).
