# Iqra roadmap · Iteration 46

[Previous plan](ROADMAP-45.md) · [Results](ITERATIONS.md#iteration-45)

## Move a private notebook to another copy of the same book

### Reason to start here

A notebook survives a rebuild. Its [separate EPUB or KEPUB](NOTEBOOK.md#take-your-notebook-with-you) is readable anywhere, but a project backup excludes personal writing. Deleting the project still removes its editable notebook. The next useful step is a deliberate way to move those entries without changing what a normal book or backup contains.

### 1. Save a separate file

Offer a local, versioned notebook file from the notebook itself. Show the entry count and explain that it contains private writing. Include only the information needed to recognize the source PDF, preserve original text and comments, and locate the saved passage or spread. Leave the PDF, page images, covers, computer paths and other projects out. Keep the current reading editions available.

### 2. Preview a restore

Require the same source PDF. A matching title is insufficient. Before changing anything, distinguish entries that can reopen, exact duplicates, unplaced passages and conflicting edits. Show the original quotation and PDF page range when an anchor is uncertain. Keep both copies of a conflict unless the reader makes a choice. Cancel and stale-book responses must leave existing notes untouched.

### 3. Test the round trip

Try a restored project, a book with a revised paragraph, two copies with the same title but different PDFs, an RTL spread, an English and Jawi quotation, a full notebook and a malformed file. Check import twice, a stale second tab and an interrupted write. Confirm the reading edition, regular exports, project backups and library bundles still respect the same privacy boundaries. Keep this work local and optional.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
