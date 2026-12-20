# Your reading notebook

Open a saved book in **Reading preview**. The notebook icon sits above the screen beside the type or zoom controls. Each book has its own notebook.

![A saved passage with its source page, comment and download options](notebook.png)

- **Remember a line.** Select text in one paragraph, even across italics or bold type. Choose **Save passage**, add an optional thought and save. The quotation keeps the original spelling.
- **Mark a place.** Open **Notebook → Bookmark here**. You can mark a text position, a full-page illustration or a specific half of a split spread.
- **Return later.** Select **Read passage** or **Go to bookmark**. The selected words appear highlighted in the current reader layout. The notebook shows the newest entries first and adds a search box after three entries.
- **Revise a note.** The pencil changes your comment. The bin removes just that entry after confirmation. To change the quotation, save a new selection.

Save any edits to the book before creating or opening an entry. For a passage crossing printed pages, the location names the paragraph’s source range. Reader screen numbers can change with type size.

## Take your notebook with you

Under **Download notes**, choose **EPUB** or **KEPUB**. KEPUB appears when the converter is installed. Iqra builds a new book titled *Reading notes · [book title]*. The first selected chapter names the source. A line beside your quotation follows the direction of the text. See [A reader’s notebook](READING_PROOFS.md#what-to-inspect) for an English and Jawi example. A contents entry opens each chapter you marked. Bookmarks use the printed location and any comment. Passages include your exact selection. No original page images are copied.

The file lists entries in PDF order within each chapter. Entries on the same page keep the order you saved them. Both formats go through the regular validation and content checks. This is a readable copy. It cannot restore editable notes to another project. Keep the file private if it contains personal writing.

![Two quotations beside the original English and Jawi text in the offline gallery](notebook-proof.png)

## If the words change

A passage stores the exact text you selected. An unchanged paragraph reopens at its saved character position. After a correction or a rebuild, Iqra can follow a unique match in the same PDF page range. A repeated or missing passage keeps its quotation and your comment. **View PDF page** opens the source when it is still in the selected page range.

Rebuilding the book or undoing a rebuild leaves the notebook in place. When another window saves a change, reopen the notebook or book before continuing. This prevents an earlier copy from replacing a later edit.

## Privacy and limits

Notebook entries are stored on the same computer as the library. They stay out of regular book downloads, library bundles and project backups. Deleting a project removes its notebook. Closing the dialog or following another Iqra book address in the same tab prompts before discarding unsaved writing. Cancel to keep typing. While a save is in progress, Iqra stays on the current book. Wait for the save message before leaving.

A book can hold 300 entries. A selection can use up to 1,800 text units and a comment up to 1,200. A single emoji may use more than one unit. Saving a bookmark stores a position, without copying the original illustration.

[API checks](../tests/test_notebook.py) · [Reader checks](../tests/browser/notebook.spec.cjs)
