# When a byline could also be a name

In Malay and Indonesian, *oleh* can mean *by*. It can also be someone's given name. When the PDF leaves this unclear, open **Book details** and look for **Check name**. The card shows the line, the source page and how confidently Iqra identified a credit. You still choose where the person's name starts.

For a single line reading *Oleh Koval* with no PDF language tag, Iqra initially puts *Koval* in the Author field. Select **Oleh Koval** to use the full name, select **Koval** to use the shorter reading, or type your own credit. A check marks the current draft value. **Detect from PDF** can refresh suggestions on older projects without replacing your edits.

Choose **Save book details** to update your library, then **Export book** to refresh the downloads. The original title page stays intact.

## What changes the suggestion

| PDF evidence | Result |
| --- | --- |
| A single *Oleh Koval* line, language missing, undetermined or multilingual | Offer both readings. Printed text gives high byline confidence and OCR gives medium confidence. Compare a scan with the original. |
| The same line in a Malay or Indonesian PDF | Suggest *Koval*. |
| The same line under an English or Ukrainian title with the corresponding PDF language tag | Suggest *Oleh Koval* with low confidence if the position fits. |
| *Oleh* on a separate line above *Koval*, or *Oleh: Koval* | Suggest *Koval* when the label and name belong together. |
| *By Oleh Koval*, *Penulis: Oleh Koval* or *Pengarang* above *Oleh Koval* | Keep the full name. |
| *Edited by Oleh Koval* | Keep the name and editor role. Changing the name manually clears the role on export. |

The [credit tests](../tests/test_credit_ambiguity.py) cover selectable text, a raster scan, explicit roles and a restored backup. The [browser check](../tests/browser/multilingual-credits.spec.cjs) follows a selection through the reader, draft, library and both downloaded creator records. The optional ambiguity flag travels with [portable copies](PORTABLE.md). Use a current version of Iqra to restore a backup containing that flag.
