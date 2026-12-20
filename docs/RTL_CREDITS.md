# Arabic and Jawi title pages

Iqra searches beyond an opening half-title for a display title and an explicit contributor credit on the same page. A printed credit can appear on one line or above a nearby name. For Arabic and Jawi, stacked rows must share a right edge or both be centered. A name on a separate line in another column, a distant row or an overlapping row cannot complete the label.

## Recognized labels

| Script | Examples in the regression PDFs |
| --- | --- |
| Arabic | من تأليف · من تاليف · للمؤلف · للمؤلفة · تأليف · بقلم |
| Jawi | دتوليس اوليه · ديتوليس اوليه · ڤنوليس · ڤڠارڠ · اوليه |

The name field keeps the printed spelling and diacritics. Evidence includes the label and source page. For example, the line *من تأليف عمر بن علي* supplies *عمر بن علي*. The original line stays in the reading text.

The detector checks for prose after an apparent label, other works by an author, credits linked to a translation or foreword, and rows that mix multiple roles. A bare Arabic-script name provides insufficient evidence. An ambiguous PDF glyph mapping can also leave the author field empty. Verify unusual names or arrangements against the title page in **Compare PDF**.

## Reproduce the check

Run `.venv/bin/python -m pytest -q tests/test_rtl_credits.py tests/test_multilingual_credits.py tests/test_*metadata*.py` with kepubify and EPUBCheck installed.

The [synthetic PDFs](../tests/test_rtl_credits.py) have a half-title, blank second sheet, full title page and a story. The tests generate a known Unicode mapping for the printed glyphs, then reopen the files through the normal detection path. Two controls deliberately omit the repaired mapping. OCR stays off to isolate selectable text.

The earlier detector passed 42 of 72 focused checks. The updated detector passed all 72. It found both default titles and authors on page three, kept the printed title and byline as editable blocks, and preserved the source bytes. EPUBCheck reported zero errors and warnings for all four downloads. Both formats retained the exact creator, author role and right-to-left page progression.

These checks cover the listed printed forms. They do not establish recognition accuracy for scanned pages or every possible contributor label. See [Malay and Indonesian credits](MULTILINGUAL_CREDITS.md) for Latin-script examples.
