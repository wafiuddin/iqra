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


def proof(client, directory, example):
    from backend.screens import Screen, render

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
        frames = {"pdf": [start, len(doc)]}

    for fmt in ("epub", "kepub"):
        path = folder / ("book.epub" if fmt == "epub" else "book.kepub.epub")
        path.write_bytes(client.get(book["exports"][fmt]).raise_for_status().content)
        options = dict(version=book["updated_at"], format=fmt, source=start, size="large", enlarged=True)
        entry = render(path, Screen(**options))
        frames[fmt] = [entry["screen"], entry["total"]]
        for screen in range(1, entry["total"] + 1):
            result = entry if entry["screen"] == screen else render(path, Screen(**options, screen=screen))
            assert result["screen"] == screen
            (folder / f"{fmt}-{screen}.png").write_bytes(b64decode(result["image"].split(",")[1]))
    print(key, "verified", frames, flush=True)
    data = book["metadata"]
    return dict(key=key, label=label, tip=tip, title=data["title"], author=data.get("author", ""), frames=frames)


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
            entries = [proof(client, destination, e) for e in examples()]
        template = Path(__file__).with_name("proof_gallery.html").read_text()
        options = "".join(f'<option value="{i}">{i + 1:02} · {escape(item["label"])}</option>'
                          for i, item in enumerate(entries))
        data = json.dumps(entries, ensure_ascii=False).replace("<", r"\u003c")
        output = template.replace("<!--OPTIONS-->", options).replace("/*CASES*/", data)
        shutil.copyfile(ROOT / "frontend/public/iqra-wordmark.svg", destination / "iqra.svg")
        (destination / "index.html").write_text(output)
        print(f"Checked {len(entries)} PDFs and {len(entries) * 2} downloads.")


if __name__ == "__main__":
    main()
