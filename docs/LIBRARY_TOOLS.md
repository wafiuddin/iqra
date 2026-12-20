# Manage library

Open **Manage library** beside the shelf controls. On smaller screens look for the folder with a gear. It works on an empty shelf and shows the whole library, even when you have a search or Favorites open. Press Escape to close it and return to the shelf.

To keep finished books in a folder, open [**Settings**](READING_LIBRARY.md#choose-an-ebook-folder) at the top of the library. A folder copy contains the reading edition. Use a project backup below if you need to keep editing in Iqra.

## Storage & backups

Iqra measures local storage when you open the dialog. Reopen it for fresh totals after a conversion.

| Item | What it counts |
| --- | --- |
| PDF | The full original file |
| Current | Saved book data, images, previews, covers, exports and other working files |
| Undo | A previous edition kept for recovery |

Sizes use binary units. One MiB is 1,024 KiB. Downloads you save outside Iqra's library use additional space.

**Back up** saves one ready book as `book.iqra.zip`. Keep this file private. It includes the original PDF and edits in an unencrypted archive. **Restore backup** accepts an intact Iqra archive up to 512 MiB and adds a new book. Your existing copy stays in place. See [Moving or backing up a book](PORTABLE.md) for archive contents and recovery.

## Download ebooks

1. Choose **Download ebooks**, then **EPUB** or **KEPUB**. The list shows completed exports that passed validation for books in a ready state.
2. Check the selection. The first 200 available books are selected by default. Choose **Clear selection** to pick individual titles. Changing formats resets the selection.
3. Choose **Download ZIP**. Extract the downloaded ZIP and transfer the `.epub` or `.kepub.epub` files to your e-reader.

For larger collections, repeat with a different selection. If a title is missing, check its conversion and validation status in the book studio and export the desired format. Files that become unavailable during download can be skipped. The ZIP contains reading copies only.

## Verification

The [browser checks](../tests/browser/library-tools.spec.cjs) use synthetic books and mocked responses. They cover on-demand usage, backup errors and retry, restore on an empty 320 px shelf, selection limits, format changes and keyboard focus. [Collection tests](../tests/test_collection.py) and [portable book tests](../tests/test_portable.py) check actual file handling in temporary libraries.

The [end-to-end manga check](../tests/browser/portable.spec.cjs) backs up an example, restores a second copy with RTL reading order, then verifies both bundled KEPUBs byte for byte against the individual downloads.
