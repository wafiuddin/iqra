"""Synthetic drop caps, wrapped display type and small-print endnotes."""
from copy import deepcopy
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import _paragraphs, _verse_layout, extract_document
from backend.models import Settings
from backend.openings import join_split_subheads, repair_opening, repair_references
from backend.storage import tool_path


def line(text, y, x=40, end=380, size=12, bold=False, italic=False, block=1):
    return {"text": text, "runs": [{"text": text, "bold": bold, "italic": italic}],
            "bbox": (x, y, end, y + size), "size": size,
            "block": block, "line": 0, "dir": (1, 0)}


def centered(text, y, half=80, size=12):
    return line(text, y, 210 - half, 210 + half, size=size, bold=True)


def opening():
    return [line("W", 104, end=67, size=33, italic=True, block=0),
            centered("The Lighthouse", 56, size=23),
            line("hen the tide rises.", 110, x=69, end=164, block=2),
            line("A lantern swings high above the quay and the keeper", 124, x=87, block=3),
            line("opens the door to the visiting children.", 138, end=308, block=3)]


def test_initial_is_part_of_the_word_and_preserves_wrapped_second_paragraph():
    source = opening()
    before = deepcopy(source)
    repaired = repair_opening(source, 420, 12)
    assert source == before
    blocks = _paragraphs(repaired, 3, 12, {})
    assert [b["type"] for b in blocks] == ["heading", "paragraph", "paragraph"]
    assert blocks[1]["text"] == "When the tide rises."
    assert blocks[1]["runs"][0]["italic"] and not blocks[1]["runs"][1]["italic"]
    assert blocks[2]["text"] == source[3]["text"] + " " + source[4]["text"]


@pytest.mark.parametrize("letter,first,word", [
    ("A", "re the doors locked?", "Are"),
    ("I", "s the lamp lit?", "Is"),
    ("I", "climb the stairs.", "I climb"),
    ("A", "visitor knocks twice.", "A visitor"),
])
def test_standalone_word_requires_evidence(letter, first, word):
    source = opening()
    source[0] = line(letter, 104, end=67, size=33)
    source[2] = line(first, 110, x=69, end=186)
    source.append(line("I climb the wall when a visitor calls.", 152))
    rows = repair_opening(source, 420, 12)
    assert rows[1]["text"].startswith(word + " ")


@pytest.mark.parametrize("case", ["number", "ordinary", "not_wrapped", "list", "rotated", "ocr", "body"])
def test_unrelated_large_glyphs_remain_untouched(case):
    source = opening()
    if case == "number":
        source[0] = line("3", 104, end=67, size=33)
    elif case == "ordinary":
        source[0]["size"] = 12
    elif case == "not_wrapped":
        source[0]["bbox"] = (40, 94, 51, 127)
    elif case == "list":
        source[2] = line("An independent list item", 110, x=69)
    elif case == "rotated":
        source[0]["dir"] = (0, 1)
    elif case == "ocr":
        source[0]["_ocr"] = True
    elif case == "body":
        source[1] = line("A normal preceding paragraph.", 60)
    assert repair_opening(source, 420, 12) == source


@pytest.mark.parametrize("outline,expected", [
    ("Part IV | The Lighthouse", "Part IV | The Lighthouse"),
    ("Part IV: A different title", "Part IV The Lighthouse"),
    (None, "Part IV The Lighthouse"),
])
def test_part_number_and_title_share_one_heading_without_invented_text(outline, expected):
    source = opening()
    source.insert(1, centered("Part IV", 24, size=16))
    rows = repair_opening(source, 420, 12, outline)
    heading = _paragraphs(rows, 1, 12, {})[0]
    assert heading["level"] == 1 and heading["text"] == expected
    assert "".join(r["text"] for r in heading["runs"]) == expected


def test_wrapped_bold_subheads_do_not_create_false_verse_pages():
    label = [centered("Summer 1910, after a week", 190, 108),
             centered("on the northern coast", 204, 88),
             centered("at dawn", 218, 32)]
    # A short centered run plus an ordinary prose row with the same center
    # can be mistaken for a four-line stanza.
    source = opening() + label + [line("There is only one light on the distant shore.", 245, x=50, end=370)]
    assert _verse_layout(source, 420)
    rows = repair_opening(source, 420, 12)
    assert not _verse_layout(rows, 420)
    blocks = _paragraphs(rows, 7, 12, {})
    assert blocks[-2]["type"] == "heading" and blocks[-2]["level"] == 2
    assert blocks[-2]["text"] == " ".join(r["text"] for r in label)
    assert blocks[-1]["text"] == source[-1]["text"]


def test_centered_stanza_stays_in_fallback():
    stanza = [centered("The air is clear", 160, 70), centered("The shore is far away", 174, 104),
              centered("The sea is calm", 188, 76), centered("Come home", 202, 44)]
    rows = stanza + [line("Two days later, they reached the harbour.", 238)]
    assert repair_opening(rows, 420, 12) == rows
    assert _verse_layout(rows, 420)


def test_only_join_split_subheads_with_an_unfinished_heading_in_the_same_chapter():
    first = centered("Letters from the", 532)
    second = centered("Harbour", 46)
    pages = [{"number": i, "width": 420, "height": 600, "lines": [row]}
             for i, row in enumerate([first, second], 1)]
    p = _paragraphs([first], 1, 12, {})[0]
    h = _paragraphs([dict(second, _opening_subhead=True)], 2, 12, {})[0]
    original = [p, h]
    separate = [{"blocks": [p]}, {"blocks": [h]}]
    join_split_subheads(separate, pages, 12)
    assert separate == [{"blocks": [p]}, {"blocks": [h]}]
    chapter = {"blocks": deepcopy(original)}
    join_split_subheads([chapter], [pages[0], dict(pages[1], page_image=True)], 12)
    assert chapter["blocks"] == original
    join_split_subheads([chapter], pages, 12)
    merged, = chapter["blocks"]
    assert merged["type"] == "heading" and merged["level"] == 2
    assert merged["source_page"] == 1 and merged["source_end_page"] == 2
    assert merged["text"] == "Letters from the Harbour"


def notes():
    source = [centered("Endnotes", 80, size=18)]
    for i, (first, last) in enumerate([
        ("1. Reed, M. 1902, https://example.org/ docs/page?", "title=waves"),
        ("2. Summer register, https://example.net/travel-", "notes/1908"),
        ("3. Archive of 1912, collected letters,", "Seaside Editions, revised series."),
    ]):
        source.extend([line(first, 132 + 24 * i, size=9),
                       line(last, 144 + 24 * i, x=56, size=9, italic=i == 2)])
    return source


@pytest.mark.parametrize("dehyphenate", [False, True])
def test_compact_notes_keep_individual_citations_url_punctuation_and_emphasis(dehyphenate):
    source = notes()
    blocks = _paragraphs(source, 1, 12, {})
    result = repair_references(blocks, source, 12, {"dehyphenate": dehyphenate})
    assert len(result) == 4
    assert result[1]["text"].endswith("https://example.org/docs/page?title=waves")
    assert result[2]["text"].endswith("https://example.net/travel-notes/1908")
    assert result[3]["runs"][-1]["italic"]
    assert all(b["_structured"] for b in result[1:])


@pytest.mark.parametrize("case", ["title", "sequence", "indent", "layout"])
def test_references_do_not_override_ambiguous_content(case):
    source = notes()
    if case == "title":
        source[0] = centered("Chapter 1", 80, size=18)
    elif case == "sequence":
        source[3] = line("8. Unrelated entry", 156, size=9)
    elif case == "indent":
        source[4] = line("A separate line.", 168, size=9)
    elif case == "layout":
        source.append(line("A new topic.", 240))
    original = _paragraphs(source, 1, 12, {})
    assert repair_references(original, source, 12, {}) == original


def test_single_letter_disappears_as_a_heading_in_both_exports(tmp_path):
    source = tmp_path / "printed.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=420, height=600)
        page.insert_text((35, 138), "W", fontsize=31)
        page.insert_text((148, 79), "The Lighthouse", fontname="hebo", fontsize=17)
        page.insert_text((66, 125), "hen the coast guard sees the morning light,\nthe little boats are already out to sea.", fontsize=11)
        page.insert_text((35, 156), "The waves are calm and the village is still asleep.", fontsize=11)
        doc.set_toc([[1, "The Lighthouse", 1]])
        doc.save(source)
    settings = Settings(cover_page=None, ocr="off").model_dump()
    result = extract_document(str(source), str(tmp_path / "assets"), settings, known_metadata={"title": "Morning"})
    items = result["chapters"][0]["blocks"]
    assert [b["text"] for b in items if b["type"] == "heading"] == ["The Lighthouse"]
    assert items[1]["text"].startswith("When the coast")
    book = dict(result, id=uuid4().hex, settings=settings)
    epub = build_epub(book, tmp_path, tmp_path / "book.epub")
    paths = [epub]
    if tool_path("kepubify"):
        paths.append(build_kepub(epub, tmp_path / "book.kepub.epub"))
    for path in paths:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            root = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            assert len(root.findall(".//{*}h1")) == 1
            assert "When the coast" in "".join(root.itertext())
