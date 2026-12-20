import base64
import io
from uuid import uuid4

from PIL import Image
import pymupdf
import pytest

from backend import epub, storage
from backend.screens import SIZES, Screen, render
from test_api import client, wait_book


@pytest.mark.parametrize("sample", ["moon", "arabic", "manga"])
def test_file_simulation_opens_the_validated_download_without_an_edit(client, sample):
    book = wait_book(client, client.post("/api/demo", params={"sample": sample}).json()["id"])
    url = "/api/books/" + book["id"]
    for fmt in book["exports"]:
        body = {"format": fmt, "source": 3, "version": book["updated_at"]}
        saved = client.get(book["exports"][fmt]).content
        for size, dims in [("compact", (360, 740)), ("large", (758, 1024))]:
            result = client.post(url+"/screen", json=dict(body, size=size, enlarged=True))
            assert result.status_code == 200, result.text[:120]
            frame = result.json()
            assert 1 < frame["screen"] <= frame["total"]
            with Image.open(io.BytesIO(base64.b64decode(frame["image"].split(",")[1]))) as image:
                assert image.mode == "L" and image.size == dims and image.getextrema()[0] < 120
            if sample == "manga":
                assert frame["screen"] == 3 and frame["total"] == 4
        assert client.get(book["exports"][fmt]).content == saved
    assert client.get(url).json() == book and len(client.get("/api/books").json()) == 1
    assert client.post(url+"/screen", json=dict(body, version="older")).status_code == 409
    assert client.post(url+"/screen", json=dict(body, size="huge")).status_code == 422
    changed = client.put(url, json={"metadata":dict(book["metadata"], title="A new title")}).json()
    assert client.post(url+"/screen", json=dict(body, version=changed["updated_at"])).status_code == 409


def annotated_book(tmp_path):
    # Page 4 has its own note block, but page 5 only appears in a span
    # beginning on page 3. A nearest-fragment lookup would open page 4.
    filler = dict(type="paragraph", source_page=2, text="The lights by the river beckoned us home to the harbour. " * 80)
    blocks = [
        filler,
        dict(type="paragraph", source_page=3, text="Beacon1", runs=[
            dict(text="Beacon"), dict(text="1", superscript=True, note_id="note-3-1")]),
        dict(filler, source_page=3, source_end_page=5),
        dict(type="footnote", source_page=4, id="note-3-1", text="1 Charted on Tuesday."),
    ]
    book = dict(id=uuid4().hex, metadata=dict(title="The logbook"), settings={}, chapters=[
        dict(title="Preface", blocks=[dict(type="paragraph", source_page=1, text="A trip by boat.")]),
        dict(title="Logbook", blocks=blocks),
    ])
    return epub.build_epub(book, tmp_path, tmp_path / "logbook.epub")


@pytest.mark.parametrize("fmt", ["epub", "kepub"])
def test_source_page_aliases_and_note_links_reach_their_rendered_text(tmp_path, fmt):
    path = annotated_book(tmp_path)
    if fmt == "kepub":
        if not storage.tool_path("kepubify"):
            pytest.skip("Install kepubify to inspect the KEPUB version")
        path = epub.build_kepub(path, tmp_path / "logbook.kepub.epub")
    assert not epub.validate_structure(path)
    with pymupdf.open(path) as doc:
        for size, (width, height) in SIZES.items():
            for enlarged in (False, True):
                doc.layout(width=width, height=height, fontsize=22 if enlarged else 16)
                # Find the visible words independently of MuPDF's link resolver.
                pages = [p.get_text() for p in doc]
                reference, note = [next(n for n, text in enumerate(pages, 1) if word in text)
                                   for word in ("Beacon", "Charted")]
                assert 2 < reference < note
                request = Screen(format=fmt, source=3, version="test", size=size, enlarged=enlarged)
                start = render(path, request)
                end = render(path, request.model_copy(update={"source": 4}))
                assert (start["screen"], end["screen"]) == (reference, note)
                assert render(path, request.model_copy(update={"source": 5})) == start
                for frame, target in [(start, note), (end, reference)]:
                    link, = frame["links"]
                    assert link["screen"] == target
                    assert 0 <= link["x"] < link["x"] + link["width"] <= 1
                    assert 0 <= link["y"] < link["y"] + link["height"] <= 1


def test_hidden_markers_in_older_books_still_open_the_chapter(tmp_path, monkeypatch):
    original = epub.book_css
    monkeypatch.setattr(epub, "book_css", lambda *args, **kwargs: original(*args, **kwargs) + "\n.pagebreak { display: none; }")
    path = annotated_book(tmp_path)
    request = Screen(format="epub", source=3, version="test")
    assert render(path, request)["screen"] == 2


def test_touching_printed_fragments_share_one_keyboard_stop():
    from backend.screens import link_regions

    same_page = (4, (0, 3))
    other_position = (4, (0, 9))
    regions = [(pymupdf.Rect(0, 50, 40, 66), same_page),
               (pymupdf.Rect(80, 12, 90, 25), same_page),
               (pymupdf.Rect(0, 10, 80, 26), same_page),
               (pymupdf.Rect(90, 11, 110, 26), other_position),
               (pymupdf.Rect(120, 11, 160, 26), other_position)]
    assert [tuple(b) for b, _ in link_regions(regions)] == [
        (0, 10, 90, 26), (90, 11, 110, 26), (120, 11, 160, 26), (0, 50, 40, 66)]
    assert [b.x0 for b, _ in link_regions(regions, rtl=True)] == [120, 90, 0, 0]

def test_find_same_section_when_turning_a_saved_page_then_changing_download(tmp_path):
    if not storage.tool_path("kepubify"):
        pytest.skip("Install kepubify to compare both file layouts")
    plain = annotated_book(tmp_path)
    transformed = epub.build_kepub(plain, tmp_path / "logbook.kepub.epub")
    for path, fmt, other, alternate in ((plain, "epub", transformed, "kepub"),
                                       (transformed, "kepub", plain, "epub")):
        options = dict(version="first", source=1, format=fmt)
        start = render(path, Screen(**options))
        last = render(path, Screen(**options, screen=start["total"]))
        assert last["position"] == dict(remaining=1, progress=1)
        changed = render(other, Screen(version="first", source=1, format=alternate,
                                       size="large", enlarged=True, position=last["position"]))
        assert changed["screen"] == changed["total"]
        assert changed["image"] == render(other, Screen(
            version="first", source=4, format=alternate, size="large", enlarged=True))["image"]
        middle = render(path, Screen(**options, screen=start["total"] // 2))
        assert 0 < middle["position"]["progress"] < 1
        assert render(path, Screen(**options, position=middle["position"])) == middle
        assert render(path, Screen(**options, position=last["position"], screen=start["screen"])) == start
        assert render(path, Screen(**options, position={"remaining": 1000, "progress": 1})) == start
