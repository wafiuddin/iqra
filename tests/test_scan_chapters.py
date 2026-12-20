"""Scanned contents must agree with the physical chapter openings."""
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import pytest

from backend import extract
from backend.epub import build_epub, build_kepub, validate_structure
from backend.models import Settings
from backend.scan_chapters import filter_page_bookmarks, restore_scan_heading, scan_sections
from backend.storage import tool_path


def test_only_dense_ordered_scanner_bookmarks_are_suppressed():
    ids = [[1, f"roll_Page_{n:02}_1L", n] for n in range(1, 6)]
    real = [[1, "The valley", 2], [2, "Nightfall", 3]]
    assert filter_page_bookmarks(ids + real, 5) == real
    assert filter_page_bookmarks(ids, 20) == ids
    assert filter_page_bookmarks(ids[::-1], 5) == ids[::-1]
    assert filter_page_bookmarks(real, 5) == real
    titles = [[1, f"Chapter {n}", n] for n in range(1, 6)]
    assert filter_page_bookmarks(titles, 5) == titles


def line(text, x, y, size=10):
    return {"text": text, "size": size, "bbox": (x, y - size, x + len(text) * size * .5, y)}


def scan(number, lines):
    return {"number": number, "width": 500, "height": 700, "page_image": True,
            "ocr": True, "contents_heading": number == 1, "lines": lines}


def pages_for(doc, titles, labels):
    contents = [line("Contents", 250, 105, 20)]
    pages = [scan(1, contents)]
    doc.new_page(width=500, height=700)
    for i, (title, label) in enumerate(zip(titles, labels)):
        y = 150 + 50 * i
        contents.extend([line(title, 45, y), line(label, 440, y + 1)])
        body = [line("The birds flew over the trees and across the river.", 45, 200 + j * 16) for j in range(6)]
        pages.append(scan(i + 2, [line(title, 45, 105, 15), *body]))
        doc.new_page(width=500, height=700)
    return pages


@pytest.mark.parametrize("size", [9, 12, 13])
def test_order_wrapping_and_damaged_digits_require_independent_confirmation(size):
    rows = ["Preface", "Map", "Part I: The paper boat", "1. Voyage",
            "Part Il: Island~ tales", "2. Home", "3. Beyond"]
    with pymupdf.open() as doc:
        pages = pages_for(doc, rows, ["i", "ii", "]", "2", "3", "4", "5"])
        contents = pages[0]["lines"]
        contents[5:6] = [line("Part I:", 45, 234), line("The paper boat", 95, 250)]
        contents.extend([line("iii", 225, 690, 8), line("iv", 255, 30, 8)])
        contents.reverse()
        pages[3]["lines"][0:1] = [line("PART I", 200, 50, 18), line("The paper boat", 100, 100, 20)]
        pages[4]["lines"][0:1] = [line("Voyage", 100, 105, 15), line("1.", 45, 106, 12)]
        pages[5]["lines"][0] = line("PART II Island— tales", 45, 105, 15)
        pages[6]["lines"].insert(0, line("4", 450, 30, 8))
        pages[7]["lines"][0] = line("). Beyond", 45, 105, 15)
        outline, parsed = scan_sections(doc, pages, size)
    assert list(outline) == list(range(1, 9))
    entries = parsed[1]["blocks"][1:]
    assert [r["target_page"] for r in entries] == list(range(2, 9))
    assert [r["page_label"] for r in entries] == ["i", "ii", "1", "2", "3", "4", "5"]
    assert [r["text"] for r in entries] == [*rows[:4], "Part II: Island— tales", *rows[5:]]


@pytest.mark.parametrize("case", ["visible", "linked", "bookmarks", "ambiguous", "damaged",
                                  "competing", "conflicting", "elsewhere", "missing", "partial"])
def test_no_reconstruction_without_independent_consistent_evidence(case):
    with pymupdf.open() as doc:
        pages = pages_for(doc, ["Meadows", "Rock", "Fields", "Forest"], ["1", "2", "3", "4"])
        if case == "visible":
            pages[0].update(ocr=False)
        elif case == "linked":
            doc[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(45, 140, 130, 150), "page": 3})
        elif case == "bookmarks":
            doc.set_toc([[1, "Roads", 3]])
        elif case == "ambiguous":
            for page in pages[2:]:
                page["lines"][0]["text"] = "Meadows"
        elif case == "damaged":
            pages[0]["lines"][2]["text"] = "]"
            pages = pages[:3]
        elif case == "competing":
            pages[0]["lines"][6]["text"] = "4"
            pages[0]["lines"][8]["text"] = "5"
        elif case == "conflicting":
            pages[1]["lines"].append(line("9", 220, 690, 8))
            pages = pages[:3]
        elif case == "elsewhere":
            pages[3]["lines"] = [line("1", 220, 690, 8)]
            pages = pages[:4]
        elif case == "missing":
            pages[0]["lines"].append(line("Unaccounted for", 45, 440))
        elif case == "partial":
            pages[2]["lines"][0]["text"] += " and sea"
            pages = pages[:3]
        assert scan_sections(doc, pages, 10) == ({}, {})
        assert not any("scan_heading" in p for p in pages)


@pytest.mark.parametrize("parts", [["1.", "Voyage"], ["Voyage", "1."], ["Voyage"]])
def test_heading_repair_keeps_the_following_prose_and_refuses_unexpected_text(parts):
    page = {"number": 2, "scan_heading": ("1. Voyage", "1. VOYAGE", 105)}
    blocks = [{"type": "heading", "text": part, "_top": 80, "_bottom": 105} for part in parts]
    prose = {"type": "paragraph", "text": "They sailed.", "_top": 175, "_bottom": 190}
    restored = restore_scan_heading(blocks + [prose], page)
    assert [(b["type"], b["text"]) for b in restored] == [("heading", "1. Voyage"), ("paragraph", "They sailed.")]
    assert restored[1] is prose
    blocks[-1]["text"] += " Additional words"
    assert restore_scan_heading(blocks, page) is blocks


def test_scanned_navigation_and_split_heading_survive_export(tmp_path, monkeypatch):
    # Generate both the visible sheet and deterministic OCR rows locally.
    titles = ["1. Dawn", "2. Noon", "3. Twilight"]
    source = tmp_path / "scan.pdf"
    with pymupdf.open() as artwork, pymupdf.open() as doc:
        pages = pages_for(artwork, titles, ["1", "2", "3"])
        pages[1]["lines"][:1] = [line("1.", 45, 105, 13), line("Dawn", 95, 105, 15)]
        for sheet, page in zip(artwork, pages):
            for item in page["lines"]:
                x, _, _, y = item["bbox"]
                sheet.insert_text((x, y), item["text"], fontsize=item["size"])
            raster = doc.new_page(width=500, height=700)
            raster.insert_image(raster.rect, pixmap=sheet.get_pixmap())
        doc.set_toc([[1, f"sheet_Page_{n:02}", n] for n in range(1, 5)])
        doc.save(source, deflate=True)

    monkeypatch.setattr(extract, "resolve_ocr_language", lambda *_: "eng")
    monkeypatch.setattr("backend.scan_cleanup.recognize_scan", lambda page, *_: pages[page.number]["lines"])
    settings = Settings(cover_page=None).model_dump()
    result = extract.extract_document(str(source), str(tmp_path / "assets"), settings, known_metadata={"title": "Day"})
    assert [c["title"] for c in result["chapters"]] == ["Contents", *titles]
    for chapter in result["chapters"][1:]:
        assert [b["text"] for b in chapter["blocks"] if b["type"] == "heading"] == [chapter["title"]]
        assert chapter["blocks"][1]["text"].startswith("The birds")
    book = dict(result, id=uuid.uuid4().hex, settings=settings)
    epub = build_epub(book, tmp_path, tmp_path / "book.epub")
    files = [epub]
    if tool_path("kepubify"):
        files.append(build_kepub(epub, tmp_path / "book.kepub.epub"))
    for path in files:
        assert not validate_structure(path)
        with ZipFile(path) as archive:
            toc = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            rows = toc.findall('.//*[@class="toc-row"]')
            assert [r.get("href").split("#")[-1] for r in rows] == ["page-2", "page-3", "page-4"]
            chapter = ET.fromstring(archive.read("EPUB/chapter-2.xhtml"))
            assert "".join(chapter.find(".//{*}body").itertext()).count("1. Dawn") == 1
