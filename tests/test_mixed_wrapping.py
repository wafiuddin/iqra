"""Keep wrapped native paragraphs together across changes of script."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend.extract import _native_lines, extract_document
from backend.models import Settings
from test_illustrated_editions import compare_sheet
from test_mixed_prose import PHRASES, editions
from test_native_rtl import typeset
from test_rtl_epub import text, X


FIRST = "They listened to the waves until the small boat"
TAIL = "returned to the shore."
THREE = [FIRST, "returned to the shore while their companions", "waited by the lanterns."]
WRAPPED = [
    FIRST + " " + TAIL,
    "هنا يفوز «عمرو» و(زيد) في يوم جميل وفي بيت عمر طير صغير من نور وقمر.",
    *PHRASES[2:5],
    "ايني بوکو دان PDF 2026 دان ڤراهو کچيل ميرا دان ايني بوکو دان PDF 2026.",
]


def phrases(case):
    if case == "three":
        return [" ".join(THREE), *WRAPPED[1:]]
    index = {"latin": 0, "arabic": 1, "jawi": 5}.get(case)
    if index is None:
        return WRAPPED
    return [WRAPPED[i] if i == index else phrase for i, phrase in enumerate(PHRASES)]


def wrapped_pdf(case="together"):
    with fitz.open() as doc:
        page = doc.new_page()
        doc.set_metadata({"author": "Lisa", "title": "Coastal towns"})
        parts = phrases(case)
        order = [2, 5, 0, 4, 1, 3] if case == "shuffled" else range(len(parts))
        for i in order:
            value = parts[i]
            y = 74 + 94 * i
            if i == 0 and case == "three":
                page.insert_text((45, y + 24), "\n".join(THREE), fontsize=17)
            elif i == 0 and value == WRAPPED[0]:
                first = {"short": "One boat", "sentence": FIRST + "."}.get(case, FIRST)
                last = TAIL.capitalize() if case == "capital" else TAIL
                if case == "different-block":
                    page.insert_text((45, y + 24), first, fontsize=17)
                elif case in ("indented", "parallel", "overlap"):
                    page.insert_text((45, y + 24), first, fontsize=17)
                    offset = {"indented": 47, "parallel": 24, "overlap": 35}[case]
                    page.insert_text((45 if case == "overlap" else 74, y + offset), last, fontsize=17)
                else:
                    page.insert_text((45, y + 24), first + "\n" + last, fontsize=17,
                                     fontname="heit" if case == "shuffled" else "helv")
            elif i % 2 == 0:
                page.insert_text((45, y + 24), value, fontsize=17)
            elif i == 1 and case == "rtl-indent":
                typeset(page, y, "هنا يفوز «عمرو» و(زيد) في يوم جميل وفي بيت عمر")
                typeset(page, y + 32, "طير صغير من نور وقمر.", x1=506)
            elif i == 1 and case == "rtl-sentence":
                typeset(page, y, "هنا يفوز «عمرو» و(زيد) في يوم جميل وفي بيت عمر.<br>طير صغير من نور وقمر.")
            elif i == 1 and case == "switch":
                typeset(page, y - 33, value, x0=170)
            elif i == 3 and case == "missing-map":
                typeset(page, y, "قصة قلم جديد")
            else:
                typeset(page, y, value, x0=170)
        if case == "different-block":
            page.insert_text((45, 121), TAIL, fontsize=17)
        return doc.tobytes(deflate=True)


def convert(folder, case, mode):
    original = wrapped_pdf(case)
    source = folder / "coast.pdf"
    source.write_bytes(original)
    settings = Settings(cover_page=None, mode=mode).model_dump()
    book = extract_document(str(source), str(folder / "assets"), settings)
    assert source.read_bytes() == original
    assert book["stats"]["ocr_pages"] == 0
    if mode != "facsimile":
        assert any(w["code"] == "rtl_review" for w in book["warnings"])
    return dict(book, id=uuid4().hex, settings=settings)


@pytest.mark.parametrize("case,mode", [
    ("latin", "auto"), ("arabic", "auto"), ("jawi", "auto"),
    ("together", "auto"), ("shuffled", "auto"), ("three", "auto"), ("together", "reflow"),
    ("switch", "reflow"),
])
def test_mixed_wrapping_stays_within_each_paragraph(tmp_path, case, mode):
    book = convert(tmp_path, case, mode)
    expected = phrases(case)
    original = (tmp_path / "coast.pdf").read_bytes()
    with fitz.open(tmp_path / "coast.pdf") as pdf:
        rows = sorted(_native_lines(pdf[0], fitz.TEXTFLAGS_DICT), key=lambda r: r["bbox"][1])
        assert len(rows) == {"latin": 7, "arabic": 7, "jawi": 7, "three": 10}.get(case, 9)
        assert " ".join(row["text"] for row in rows) == " ".join(expected)
    assert book["stats"]["preserved_pages"] == 0
    assert any(w["code"] == "complex_reflow" for w in book["warnings"]) == (case == "switch")
    assert book["metadata"]["language"] == "en"
    chapter, = book["chapters"]
    assert [row["text"] for row in chapter["blocks"]] == expected
    assert [row["type"] for row in chapter["blocks"]] == ["paragraph"] * 6
    if case == "shuffled":
        assert [r["text"] for r in chapter["blocks"][0]["runs"] if r["italic"]] == [FIRST, TAIL]
    for documents, package, _ in editions(book, tmp_path):
        rows = list(documents["EPUB/chapter-1.xhtml"].iter(X + "p"))
        assert [text(row) for row in rows] == expected
        assert [row.get("dir", "ltr") for row in rows] == ["ltr", "rtl"] * 3
        assert package.find("{*}spine").get("page-progression-direction", "ltr") == "ltr"
        if case == "shuffled":
            assert [text(node) for node in rows[0].iter(X + "em")] == [FIRST, TAIL]
    assert (tmp_path / "coast.pdf").read_bytes() == original


@pytest.mark.parametrize("case", ["short", "sentence", "capital", "indented", "parallel", "overlap",
                                  "different-block", "rtl-indent", "rtl-sentence", "switch", "missing-map", "facsimile"])
def test_unverified_wrap_preserves_the_printed_sheet(tmp_path, case):
    book = convert(tmp_path, case, "facsimile" if case == "facsimile" else "auto")
    assert book["stats"]["preserved_pages"] == 1
    block, = book["chapters"][0]["blocks"]
    with fitz.open(tmp_path / "coast.pdf") as pdf:
        compare_sheet(pdf[0], (tmp_path / "assets" / block["src"]).read_bytes())
    for documents, _, _ in editions(book, tmp_path):
        images = [img.get("src") for doc in documents.values() for img in doc.iter(X + "img")]
        assert images == ["images/page-1.jpg"]
