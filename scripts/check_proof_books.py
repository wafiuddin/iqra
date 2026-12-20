"""Create a local gallery from generated regression PDFs and their real downloads."""
import argparse
from base64 import b64decode
from html import escape
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from scripts.check_samples import completed_book


def examples():
    # Import only after isolating the app. Use the same examples as the
    # regression tests so the gallery cannot drift to easier versions.
    from test_mixed_wrapping import wrapped_pdf, WRAPPED
    from test_column_rules import ruled_pdf, reading_order
    from test_numbered_margins import margin_pdf, expected
    from test_inline_styles import log_pdf
    import test_plain_notes as notes
    from test_long_compounds import compound_pdf, EXPECTED
    import test_multilingual_credits as latin
    import test_rtl_credits as rtl

    yield ("coast", "Two scripts, one page", "Follow six paragraphs down the page. Arabic and Jawi start on the right. "
           "The English sentence about a small boat wraps onto a second printed line.",
           wrapped_pdf(), 1, WRAPPED)
    yield ("ferries", "Two newspaper columns", "Read the left article through L12 before starting R01. "
           "L03 and R04 should stay italic.", ruled_pdf(267, "gutter"), 1, reading_order(267, "none"))
    yield ("lanterns", "Alternating footers", "Follow the lanterns through the narrow channel across the first page turn. "
           "The printed footer should stay out of the sentence.", margin_pdf(), 1, expected())
    yield ("log", "Emphasis and raised type", "Only the first west is bold. Italics continue through three sentences. "
           "The final 1 sits above the line.", log_pdf(), 1, "Call west or west before sunset. Wait! Then listen.1")
    yield ("engine", "A word across two pages", "Compare the two occurrences of state-of-the-art. "
           "The second spans the PDF page turn and ends in italics.", compound_pdf(), 1, [EXPECTED])
    for lang, label, fixture in [("ms", "Malay", latin), ("id", "Indonesian", latin),
                                 ("ar", "Arabic", rtl), ("ms-Arab", "Malay Jawi", rtl)]:
        yield (lang, label + " title page", "Compare the credit on page 3 with the title and author above. "
               "Look back at the shorter title on the first page.", fixture.credit_pdf(lang), 3,
               dict(language=lang, title=fixture.TITLES[lang], author=fixture.NAMES[lang]))

    yield ("harbour", "Two numbered footnotes", "Follow the two raised numbers. The second note wraps onto an "
           "italic line in the PDF. Both references and their returns work in the downloaded book.",
           notes.notes_pdf(mixed=True), 1, "2. " + notes.SECOND)


def check_text(book, expected):
    rows = [b["text"] for c in book["chapters"] for b in c["blocks"]]
    if isinstance(expected, dict):
        assert all(book["metadata"].get(k) == v for k, v in expected.items())
        assert book["metadata_detection"]["author"]["page"] == 3
        assert expected["author"] in " ".join(rows)
    elif isinstance(expected, str):
        assert expected in rows
    else:
        assert rows == list(expected)


def notebook_files(client, book, folder):
    """Read the same two passages in a separate, local notebook."""
    from backend.epub import validate_epub

    endpoint = f"/api/books/{book['id']}/notebook"
    version = dict(revision=0, updated_at=book["updated_at"])
    chapter = book["chapters"][0]
    rows = chapter["blocks"]
    selected = [(rows[0], "Listen for the moment the boat returns."),
                (rows[3], "The little red boat · ڤراهو")]
    for row, note in selected:
        mark = dict(chapter_id=chapter["id"], block_id=row["id"], kind="passage",
                    start=0, quote=row["text"], note=note)
        result = client.post(endpoint, json={**version, **mark}).raise_for_status().json()
        version["revision"] = result["revision"]
    assert len(result["entries"]) == 2
    for fmt, filename in [("epub", "book.epub"), ("kepub", "book.kepub.epub")]:
        response = client.post(f"{endpoint}/download/{fmt}", json=version).raise_for_status()
        path = folder / filename
        path.write_bytes(response.content)
        report = validate_epub(path)
        assert report["engine"] == "EPUBCheck" and report["status"] == "passed", report
        assert any("0 fatals / 0 errors / 0 warnings" in line for line in report["messages"]), report
        with zipfile.ZipFile(path) as archive:
            xml = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            passages = ["".join(e.itertext()) for e in xml.findall(".//{*}blockquote")]
            assert passages == [row["text"] for row, _ in selected]
            text = "".join(xml.itertext())
            assert all(note in text for _, note in selected)
            assert rows[2]["text"] not in text
    assert client.get(f"/api/books/{book['id']}").json() == book


def screens(folder, version, start, last):
    from backend.screens import Screen, render

    frames = {"pdf": [start, last]}
    for fmt in ("epub", "kepub"):
        path = folder / ("book.epub" if fmt == "epub" else "book.kepub.epub")
        options = dict(version=version, format=fmt, source=start, size="large", enlarged=True)
        entry = render(path, Screen(**options))
        frames[fmt] = [entry["screen"], entry["total"]]
        for screen in range(1, entry["total"] + 1):
            result = entry if entry["screen"] == screen else render(path, Screen(**options, screen=screen))
            assert result["screen"] == screen
            (folder / f"{fmt}-{screen}.png").write_bytes(b64decode(result["image"].split(",")[1]))
    print(folder.name, "verified", frames, flush=True)
    return frames


def proof(client, directory, example):
    key, label, tip, pdf, start, expected = example
    folder = directory / key
    folder.mkdir()
    response = client.post("/api/books", files={"file": (key + ".pdf", pdf, "application/pdf")},
                           data={"settings": json.dumps(dict(cover_page=None, ocr="off"))})
    book, source = completed_book(client, response)
    assert source == pdf
    check_text(book, expected)
    (folder / "source.pdf").write_bytes(source)
    with pymupdf.open(stream=source, filetype="pdf") as doc:
        for page in doc:
            scale = 960 / page.rect.width
            page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).save(folder / f"pdf-{page.number + 1}.png")
        last = len(doc)

    for fmt in ("epub", "kepub"):
        path = folder / ("book.epub" if fmt == "epub" else "book.kepub.epub")
        path.write_bytes(client.get(book["exports"][fmt]).raise_for_status().content)
        if key == "harbour":
            with zipfile.ZipFile(path) as archive:
                chapter = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
                assert [link.get("href") for link in chapter.findall(".//{*}a")] == [
                    "#note-1-1", "#note-1-2", "#ref-note-1-1", "#ref-note-1-2"]
                returns = chapter.findall(".//{*}aside//{*}a")
                assert ["".join(a.itertext()) for a in returns] == ["1", "2"]
                assert returns[0].find(".//{*}strong") is not None
    data = book["metadata"]
    yield dict(key=key, label=label, tip=tip, title=data["title"], author=data.get("author", ""),
               frames=screens(folder, book["updated_at"], start, last))
    if key == "coast":
        notes = directory / "notebook"
        notes.mkdir()
        for path in [folder / "source.pdf", *folder.glob("pdf-*.png")]:
            shutil.copyfile(path, notes / path.name)
        notebook_files(client, book, notes)
        yield dict(key="notebook", label="A reader’s notebook", title="Reading notes · " + data["title"],
                   author="", tip="Compare the first and fourth passages with two personal notes. "
                   "The notebook is a separate ebook. Choose the first example to read the full edition.",
                   frames=screens(notes, book["updated_at"], start, last))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-to", type=Path, required=True, help="New folder for the self-contained gallery.")
    destination = parser.parse_args().save_to.resolve()
    if not __debug__ or destination.exists() or not destination.parent.is_dir():
        parser.error("Enable Python assertions and choose a new folder inside an existing directory.")
    with tempfile.TemporaryDirectory(prefix="iqra-proofs-") as tmp:
        os.environ["IQRA_DATA_DIR"] = tmp
        os.environ.pop("FOLIO_DATA_DIR", None)
        from backend import main as studio
        from backend.storage import BOOKS

        assert BOOKS.parent == Path(tmp).resolve()
        destination.mkdir()
        with TestClient(studio.app) as client:
            entries = [item for example in examples() for item in proof(client, destination, example)]
        template = Path(__file__).with_name("proof_gallery.html").read_text()
        options = "".join(f'<option value="{i}">{i + 1:02} · {escape(item["label"])}</option>'
                          for i, item in enumerate(entries))
        data = json.dumps(entries, ensure_ascii=False).replace("<", r"\u003c")
        output = template.replace("<!--OPTIONS-->", options).replace("/*CASES*/", data)
        shutil.copyfile(ROOT / "frontend/public/iqra-wordmark.svg", destination / "iqra.svg")
        (destination / "index.html").write_text(output)
        print(f"Checked {len(entries)} comparisons and {len(entries) * 2} downloads.")


if __name__ == "__main__":
    main()
