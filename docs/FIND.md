# Find in book

Open **Find in book** under **Contents** in Reading preview or Edit chapters. Enter a word or phrase. Results show the chapter, PDF page and matching text in context. Choose a result or press Enter for the first one. Use **Show more** for another group of 40 results. Escape closes the dialog.

- **Reading preview** jumps to the matching words, even inside a long paragraph. Supporting browsers highlight the match. Other browsers outline the matching block. A jump updates your usual reading position on this device.
- **Edit chapters** selects the original characters in the text field. You decide what to change. Search again to include unsaved corrections.
- **Arabic and Jawi** searches can omit vowel marks and elongation. Results preserve the original spelling, punctuation and marks. Distinct Jawi letters stay distinct.

Search runs inside this browser. Iqra saves no search query. Cancelling or selecting a match never saves text or makes a new download.

## Limits

Search covers the text of one saved or draft block at a time. This includes captions, printed contents titles, index entries and notes. A phrase spanning separate paragraphs will not match. Printed folio labels stored separately, generated titles, image descriptions and the pixels of an illustration are outside the search. Whole-page image books have no searchable blocks.

## Verification

[Browser cases](../tests/browser/find-in-book.spec.cjs) put two chapters on the same source page. They jump across italic and bold runs in a long paragraph, enlarge text, reopen the book and locate a note. A 360 px test pages through 210 matches, distinguishes ڤ from ف, searches around an emoji and vowel marks, selects a caption and checks a draft correction without saving it.

## Find a word from a scanned page

Open **Compare PDF → Check OCR lines → Find other uses**. Iqra searches for the first highlighted word in the saved line. If both readings match, the search starts with the first word. Select a different word in **Correction** before opening the search to use it instead. You can change the query in the search field.

Choose a result to see that passage beside the PDF. Escape returns to the same scan line. Apply or clear pending corrections before starting this search. Each choice stays local. Searching never accepts a reading or replaces another occurrence.

## Narrow the results

**Whole words** keeps a short query like `la` out of `laut`, `pelaut` and `la-la`. It treats letters, combining marks, numbers and connector punctuation as part of a word. A hyphen or apostrophe between letters also keeps them together. **Match case** distinguishes `La` from `la`. Both filters start off and reset the results to the first screen when changed. The usual Arabic search normalization still applies. Word boundaries follow this character rule, so languages without spaces may work better with Whole words off.

## Check a hamza or vowel

Enter an Arabic-script query. Turn on **Match Arabic marks** to distinguish أمل, امل and أملُ. The default search groups them together. The filter still treats a precomposed letter and the same letter with a combining mark alike, and ignores elongation. It keeps a final vowel attached to its letter. Choose a result to select the original text, including its marks. The next search starts with the filter off.
