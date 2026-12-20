"""A PDF span boundary is optional in a printed footnote number."""
from uuid import uuid4

import pymupdf as fitz
import pytest

from backend.extract import extract_document
from backend.models import Settings
from backend.print_layout import split_notes
from test_mixed_prose import editions
from test_print_layout import line
from test_rtl_epub import X, text


FIRST = "Harbour log, entry number three."
SECOND = "The coastal light was moved to higher ground after the storm."


def notes_pdf(mixed=False):
    with fitz.open() as doc:
        doc.set_metadata({"title": "Harbour records", "author": "Ana Lim"})
        page = doc.new_page(width=425, height=600)
        page.insert_text((44, 85), "Chapter 1", fontsize=21)
        for i, words in enumerate(["The tide was low in the quiet harbour.", "Old charts show a distant building."]):
            y = 130 + i * 37
            page.insert_text((44, y), words, fontsize=12)
            width = fitz.get_text_length(words, fontsize=12)
            page.insert_text((44 + width, y - 5), str(i + 1), fontsize=8)
        page.insert_text((44, 207), "There were no boats to be seen on the far side of the island.", fontsize=12)
        page.insert_text((44, 223), "The tide was beginning to turn against the prevailing wind.", fontsize=12)
        if mixed:
            page.insert_text((44, 464), "1", fontsize=9, fontname="hebo")
            page.insert_text((49, 464), " " + FIRST, fontsize=9)
        else:
            page.insert_text((44, 464), "1. " + FIRST, fontsize=9)
        page.insert_text((44, 477), "2. The coastal light was moved to higher", fontsize=9)
        page.insert_text((54, 490), "ground after the storm.", fontsize=9, fontname="heit")
        return doc.tobytes(deflate=True)


@pytest.mark.parametrize("mixed", [False, True])
def test_native_plain_and_mixed_notes_keep_separate_destinations(tmp_path, mixed):
    source = tmp_path / "source.pdf"
    original = notes_pdf(mixed)
    source.write_bytes(original)
    settings = Settings(cover_page=None, ocr="off").model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings)
    book = dict(result, settings=settings, id=uuid4().hex)
    chapter, = book["chapters"]
    blocks = chapter["blocks"]
    expected = [("1 " if mixed else "1. ") + FIRST, "2. " + SECOND]
    assert [b["text"] for b in blocks if b["type"] == "footnote"] == expected
    assert [b["id"] for b in blocks[-2:]] == ["note-1-1", "note-1-2"]
    assert [r["note_id"] for b in blocks for r in b.get("runs", []) if r.get("superscript")] == [
        "note-1-1", "note-1-2"]
    assert [w["pages"] for w in result["warnings"] if w["code"] == "notes_linked"] == [[1]]
    for documents, _, _ in editions(book, tmp_path):
        chapter = documents["EPUB/chapter-1.xhtml"]
        assert [link.get("href") for link in chapter.iter(X + "a")] == [
            "#note-1-1", "#note-1-2", "#ref-note-1-1", "#ref-note-1-2"]
        assert [text(note).removeprefix("↩ ") for note in chapter.iter(X + "aside")] == expected
        assert [text(em) for em in chapter.iter(X + "em")] == ["ground after the storm."]
    assert source.read_bytes() == original


def reference(number, y, words="A record of the crossing."):
    return line(words + number, y, runs=[{"text": words}, {"text": number, "superscript": True}])


def rule(**options):
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=600)
        page.draw_line(options.pop("start", (40, 460)), options.pop("end", (140, 460)), **options)
        return page.get_drawings()


@pytest.mark.parametrize("label", ["7.", "7)", "7"])
def test_a_lone_plain_note_needs_a_short_visible_rule(label):
    body = reference("7", 250)
    note = line(label + " Drawn in pencil.", 470, size=9)
    rows = [body, note]
    assert split_notes(rows, 12, 600, drawings=rule(), width=400) == ([body], [("7", [note])])
    for drawings in ([], rule(color=(1, 1, 1)), rule(width=8), rule(end=(399, 460)),
                     rule(start=(40, 380), end=(140, 380)), rule(start=(88, 460))):
        assert split_notes(rows, 12, 600, drawings=drawings, width=400) == (rows, [])


def test_numbered_caption_leaves_dedicated_markers_and_year_continuations_alone():
    body = [line("3. Cropped detail.", 230, size=9), reference("2", 330)]
    rows = [line("2 The boat was moved in", 480, size=9, runs=[{"text": "2"}, {"text": " The boat was moved in"}]),
            line("1920 during the flood.", 493, size=9)]
    assert split_notes(body + rows, 12, 600) == (body, [("2", rows)])


@pytest.mark.parametrize("mixed, lead, tail, caption", [
    (False, "The harbour register was signed on", "12 June 1931, before the storm.", False),
    (True, "The signal was visible from", "3 nautical miles east of the pier.", False),
    (True, "The harbour register was signed on", "1 June 1931, before the storm.", True),
    (False, "Consult the original harbour register.", "", True),
])
def test_hanging_numbers_and_detached_caption_preserve_links(tmp_path, mixed, lead, tail, caption):
    words = ["The lighthouse was built to guide fishing boats home.", "The old charts show a distant building."]
    label = "3. The wooden lighthouse."
    with fitz.open() as doc:
        page = doc.new_page(width=425, height=600)
        for i, sentence in enumerate(words):
            y = 110 + 45 * i
            page.insert_text((44, y), sentence, fontsize=12)
            if mixed or i == 0:
                x = 44 + fitz.get_text_length(sentence, fontsize=12)
                page.insert_text((x, y - 5), str(i + 1), fontsize=8)
        page.insert_text((44, 205), "The harbour light shone out across the water.", fontsize=12)
        # Body type must remain dominant even on the two-note page with a caption.
        page.insert_text((44, 221), "The fishermen lifted one final trawl before the wind rose.", fontsize=12)
        if caption:
            page.insert_text((128, 330), label, fontsize=9)
        page.draw_line((44, 447), (144, 447))
        page.insert_text((44, 464), "1", fontsize=9, fontname="hebo")
        page.insert_text((49, 464), " " + lead, fontsize=9)
        if tail:
            page.insert_text((54, 477), tail, fontsize=9)
        if mixed:
            page.insert_text((44, 490), "2. " + SECOND, fontsize=9)
        original = doc.tobytes()
    source = tmp_path / "source.pdf"
    source.write_bytes(original)
    settings = Settings(cover_page=None, ocr="off").model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings)
    book = dict(result, settings=settings, id=uuid4().hex)
    blocks = book["chapters"][0]["blocks"]
    expected = [" ".join(["1", lead, tail]).strip()] + (["2. " + SECOND] if mixed else [])
    assert [b["text"] for b in blocks if b["type"] == "footnote"] == expected
    assert [b["text"] for b in blocks if b["text"] == label] == ([label] if caption else [])
    refs = ["note-1-1", "note-1-2"][:len(expected)]
    assert [r.get("note_id") for b in blocks for r in b.get("runs", []) if r.get("superscript")] == refs
    for documents, _, _ in editions(book, tmp_path):
        chapter = documents["EPUB/chapter-1.xhtml"]
        assert [text(a).removeprefix("↩ ") for a in chapter.iter(X + "aside")] == expected
        assert [a.get("href") for a in chapter.iter(X + "a")] == [
            f"#{prefix}{ref}" for prefix in ("", "ref-") for ref in refs]
    assert source.read_bytes() == original


@pytest.mark.parametrize("tail, x, y, lead", [
    ("12 June 1931.", 40, 493, "The log was dated"),
    ("12 June 1931.", 90, 493, "The log was dated"),
    ("12 June 1931.", 50, 515, "The log was dated"),
    ("12 June 1931.", 50, 493, "The log was lost."),
    ("12. Another source.", 50, 493, "The log was dated"),
    ("12) Another source.", 50, 493, "The log was dated"),
])
def test_indentation_alone_does_not_merge_an_unconfirmed_marker(tail, x, y, lead):
    one = line("1 " + lead, 480, size=9, runs=[{"text": "1"}, {"text": " " + lead}])
    rows = [reference("1", 150), one, line(tail, y, size=9, left=x)]
    assert split_notes(rows, 12, 600) == (rows, [])


def test_single_plain_note_needs_real_rule_in_source(tmp_path):
    with fitz.open() as doc:
        page = doc.new_page(width=425, height=600)
        words = "We watched the quiet harbour until the last ship returned."
        page.insert_text((44, 110), words, fontsize=12)
        page.insert_text((44 + fitz.get_text_length(words, fontsize=12), 105), "1", fontsize=8)
        page.insert_text((44, 130), "The harbour light shone out across the water.", fontsize=12)
        page.insert_text((44, 464), "1. " + FIRST, fontsize=9)
        for ruled in (False, True):
            if ruled:
                page.draw_line((44, 447), (144, 447))
            source = tmp_path / "source.pdf"
            source.write_bytes(doc.tobytes())
            settings = Settings(cover_page=None, ocr="off").model_dump()
            result = extract_document(str(source), str(tmp_path / "assets"), settings)
            blocks = result["chapters"][0]["blocks"]
            assert blocks[-1]["type"] == ("footnote" if ruled else "paragraph")
            assert blocks[-1]["text"] == "1. " + FIRST
            assert any(w["code"] == "notes_linked" for w in result["warnings"]) == ruled


@pytest.mark.parametrize("case", ["missing", "extra", "duplicate", "reverse", "skip", "power", "order",
                                  "scan", "caption", "inset", "unmatched", "small-gap", "mixed"])
def test_unproven_matches_do_not_move_or_relabel_text(case):
    first = reference("1", 150)
    second = reference("2", 200)
    one = line("1. The harbour.", 470, size=9)
    two = line("2. The crossing.", 484, size=9)
    rows = [first, second, one, two]
    if case == "missing":
        rows.remove(second)
    elif case == "extra":
        rows.insert(2, reference("3", 230))
    elif case == "duplicate":
        rows.insert(2, reference("1", 230))
    elif case == "reverse":
        rows[:2] = [reference("2", 150), reference("1", 200)]
    elif case == "skip":
        rows[1], rows[3] = reference("3", 200), line("3. The crossing.", 484, size=9)
    elif case == "power":
        rows[1] = reference("2", 200, "The area was measured in m")
    elif case == "order":
        rows[2:] = [line("2. The crossing.", 470, size=9), line("1. The harbour.", 484, size=9)]
    elif case == "scan":
        two["_ocr"] = True
    elif case == "caption":
        rows.append(line("A distant caption", 560, size=9))
    elif case == "inset":
        rows[3] = line("2. The crossing.", 484, size=9, left=95)
    elif case == "unmatched":
        rows.append(line("3. The lighthouse.", 498, size=9))
    elif case == "small-gap":
        rows[1] = reference("2", 456)
    else:
        # A plain second number cannot just become part of note 1.
        rows[2] = line("1 The harbour.", 470, size=9, runs=[{"text": "1"}, {"text": " The harbour."}])
        rows.remove(second)
    assert split_notes(rows, 12, 600, drawings=rule(), width=400) == (rows, [])
