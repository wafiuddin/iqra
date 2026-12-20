# Words split across PDF lines

A line ending with a hyphen can mark a word break, a compound, a repeated word or part of a web address. Iqra [uses the text of the selected PDF pages](../backend/word_wrap.py) to decide how to join a confirmed wrap. Only native PDF lines provide evidence for a compound spelling. OCR guesses cannot establish one.

## Reference cases

The [wrap tests](../tests/test_word_wraps.py) create small PDFs with two exact source lines and an italic second line. Each example below runs within a page and across a page turn. The vertical bar marks a line break.

| PDF text | Before | Expected reading text |
| --- | --- | --- |
| `buku-│buku` | `bukubuku` | `buku-buku` |
| `Anak-│anak` | `Anakanak` | `Anak-anak` |
| `well-│known`, with `well-known` printed earlier | `wellknown` | `well-known` |
| `well‑│known` with U+2011 | `well‑ known` | `well‑known` |
| `extra│ordinary` with U+00AD at the break | `extra ordinary` | `extraordinary` |
| `https://example.org/field-│notes/1908` | `…/fieldnotes/1908` | `…/field-notes/1908` |
| `1940-│1945` | An extra space or a new paragraph | `1940-1945` |

## Boundaries to preserve

- Match complete repeated words of three or more letters without changing capitalization. Keep `ibu-ibu` and allow `ha-│ha` to join as `haha`.
- Require an exact printed compound. A longer token such as `re-creationist` is insufficient evidence for `re-creation`. Where both `re-creation` and `recreation` appear, keep the ordinary dehyphenation behavior.
- Keep the conversion setting effective. An ASCII `extra-│ordinary` becomes `extraordinary` with cleanup enabled and `extra- ordinary` with cleanup disabled.
- Join an in-paragraph range such as `12-15` without adding a space. Across pages, a short number is insufficient. The year rule requires two ascending years between 1000 and 2999, a single-column continuation and the existing page-edge and type-size checks.

## Verification

Run `.venv/bin/python -m pytest -q tests/test_word_wraps.py`. The original converter failed 16 of the 23 cases. Seven controls already passed. After the change, **all 23 passed**.

The normal text-coverage check ignores spaces and punctuation, so these tests compare literal characters. All 14 examples in the table passed the chapter schema check, retained the correct source page range and matched the saved styled runs. The paragraph text and italic second line matched in all 14 EPUB and 14 KEPUB files. Both formats passed structural checks. With `kepubify` and EPUBCheck installed, the KEPUB build also ran full standards validation.

### Indexes, citations and structured text

Use the same decision when reconstructing lines already identified as one index entry, source citation, chronology or note. The hanging-index test originally printed `Anakanak` and separated the two sides of a page range. It now keeps `Anak-anak`, `34-36` and the italic continuation, while `Extra-│ordinary` still joins. The layout rules that decide whether to join entries stay separate.

Compound evidence is limited to native text in the selected extraction range. A one-page retry cannot use evidence outside that range. Compare the proposed spelling with the saved text before replacing it.

## Compounds with several hyphens

The [engine example](../tests/test_long_compounds.py) prints *state-of-the-art* twice. The second occurrence crosses a line or page boundary. Previously, the break after *state-of-* produced *state-ofthe-art* in the saved book, EPUB and KEPUB. A break at either other hyphen also lost that hyphen.

Iqra checks the whole word on both sides of a confirmed break. The selected PDF pages must show one consistent unbroken spelling in native text. A printed *of-the* cannot establish *state-of-the-art*. A conflicting solid word or different hyphen pattern cancels the evidence. Case differences are allowed and the printed capitalization is retained. Without reliable evidence the existing cleanup setting still controls the join.

This check covers two to six alphabetic parts of up to 60 letters each, separated by ASCII hyphens. OCR lines cannot supply proof. The rule leaves paragraph boundaries, source pages and italic runs unchanged. It only considers one break at a time.

Run `.venv/bin/python -m pytest -q tests/test_long_compounds.py tests/test_word_wraps.py tests/test_wrap_boundaries.py`. The [reader comparison](../tests/browser/printed-lines.spec.cjs) checks that both occurrences can be found and that selecting the second PDF page still reaches the paragraph. For all three split positions, both formats passed EPUBCheck with zero errors and warnings.
