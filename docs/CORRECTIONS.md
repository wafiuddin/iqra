# Fix a repeated spelling

A scan might contain *ligbt* instead of *light* in several paragraphs. From **Reading preview** or **Edit chapters**, choose **Find in book**, type the word as it appears in the book, then choose **Review corrections**.

![Choosing which occurrences to correct in a draft](corrections.png)

1. Enter the spelling you want. Tick individual passages or choose **Select shown**. The highlighted words show the proposed result in context. Changing the spelling clears the selection.
2. Choose **Apply to draft**. **Undo corrections** restores your draft including any earlier unsaved edits. Choose **Done** when satisfied.
3. Review the result. Save and export as usual. Nothing has changed in the original PDF.

## What qualifies

[Search](FIND.md) can find approximate spellings. Correction review repeats the search against the original characters. It requires complete words or phrases, exact case, spacing and marks. For example, *la* does not match *La*, *la-la* or the end of *bola*. An unmarked Arabic word cannot replace a marked word.

Review up to 40 matches at once. Clear the selection to navigate to another results page. After applying a batch, run the search again to check what remains. Only paragraphs, quotations and list items qualify. A correction must fit inside one formatting run. Review headings, references, invalid styles, footnotes and captions individually in the editor.

[The tests](../tests/browser/corrections.spec.cjs) include dense formatting, a phrase with overlapping matches, an unsaved chapter title, undo on a 320 px screen and an italic correction checked in both downloads.
