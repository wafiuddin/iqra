# Finding authors on Malay and Indonesian title pages

Iqra checks for a full title page after a half-title, publisher line or copyright notice. The same search runs during import and when you scan for book details again. Usable embedded PDF details still take priority. Review the detected values in **Book details** before applying a new suggestion to an edited book.

## Printed evidence

| Example in the PDF | Author suggestion |
| --- | --- |
| Ditulis oleh Aisyah binti Musa | Aisyah binti Musa |
| Oleh Amir bin Adam | Amir bin Adam |
| Oleh Ayu in a Malay, Indonesian or untagged PDF | Ayu |
| By Oleh Koval | Oleh Koval |
| Pengarang followed by a nearby line reading Nur Hana | Nur Hana |
| Penulis followed by Dewi Lestari and then dan Rani Kusuma | Dewi Lestari dan Rani Kusuma |
| Penerbit Buku Ceria, Terjemahan Oleh Mira Tan or Ilustrasi Oleh Mira Tan | Keep looking |
| Oleh sebab itu, Oleh Kerana Hujan or Oleh karena itu | Keep looking |

Labels can have a colon, use upper or lower case, or sit directly above an aligned name. Search also works when a PDF omits its language tag. The author field omits the label. The recorded evidence retains the words and page number. Title-page text remains in the book.

An explicit name has high confidence on a readable text layer and medium confidence after OCR. A plausible bare name can still give a low-confidence suggestion. A distant name after a label or a name under a translation, illustration, editing or compilation credit cannot supply that fallback. A page with only a stacked label and name cannot use the name as its own title.

The checks use name-like capitalization, common name particles and the position of printed lines. Unusual casing, complex layouts and OCR errors may leave a field blank. A phrase such as *Karya Agung Melayu* can be a title, so *Karya* alone does not identify an author.

## When Oleh is a name

An explicit English credit such as *By Oleh Koval*, *Edited by Oleh Koval* or *Compiled by Oleh Koval* keeps the full name and role, including when the name appears immediately below its label.

The [name comparison](../tests/test_credit_ambiguity.py) also checks the ambiguous two-word line *Oleh Koval*. In a PDF explicitly tagged as English or Ukrainian, Iqra offers the full name with low confidence when it sits in the usual author position. The language must come from the PDF. Without a tag, *Oleh* still introduces a credit and Iqra suggests *Koval*. This can miss an unlabelled given name in an untagged book. Check the printed evidence in **Book details**. A colon after *Oleh* or a longer credit such as *Oleh Mira Tan* retains the Malay and Indonesian reading.

## Reproduce the comparison

Run `.venv/bin/python -m pytest -q tests/test_credit_ambiguity.py tests/test_multilingual_credits.py tests/test_rtl_credits.py tests/test_*metadata*.py`. Install the local Malay and Indonesian OCR data, kepubify and EPUBCheck for the complete comparison.

The [synthetic fixture](../tests/test_multilingual_credits.py) prints *Cerita Rakyat* and a publisher on page one. Page two is blank. Page three contains the full title and credit. Page four begins the story. Previously, the publisher became the author on page one, or a line close to the main title became a subtitle. The corrected search stops on page three. The tests compare evidence, printed text, source bytes and the title and creator stored in EPUB and KEPUB. Separate runs rasterize the title page at 180 dpi and exercise the local `msa` and `ind` models.

Of 69 focused checks, 18 passed before the change and 69 passed afterward. The four downloads passed EPUBCheck without warnings. The controls include English bylines, user-supplied PDF details and selectable Arabic and Jawi pages with verified Unicode mappings. The measurements cover these generated examples. Recognition quality still depends on the source.
