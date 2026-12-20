"""Only the image payload may shrink, never its reading occurrences."""
from copy import deepcopy
from io import BytesIO
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw

from backend import epub, export_assets, fidelity, screens, storage, worker
from backend.models import Settings
from test_fidelity import changed
from test_image_quality import page


def album(folder, quality="balanced", custom=False):
    assets = folder / "assets"
    assets.mkdir()
    image = page()
    image.save(assets / "page-1.jpg", quality=94, subsampling=0)
    duplicate = (assets / "page-1.jpg").read_bytes()
    (assets / "page-2.jpg").write_bytes(duplicate)
    if custom:
        (assets / "cover.jpg").write_bytes(duplicate)
    ImageDraw.Draw(image).rectangle((300, 100, 450, 230), fill="navy")
    image.save(assets / "page-3.jpg", quality=94, subsampling=0)
    rows = [dict(type="image", id=f"p{n}", text="", alt=f"Panel {n}", source_page=n, src=f"page-{n}.jpg")
            for n in range(1, 4)]
    return dict(id=uuid4().hex, settings=Settings(cover_page=None, export_quality=quality).model_dump(),
                metadata=dict(title="Lanterns", language="en"), cover=dict(source="upload" if custom else "none"),
                chapters=[dict(title="The pier", source_page=1, blocks=rows)])


@pytest.mark.parametrize("quality", ["original", "balanced", "compact"])
def test_dedup_keeps_each_occurrence_and_rejects_tampering(tmp_path, quality):
    book = album(tmp_path, quality)
    assets = tmp_path / "assets"
    originals = {p.name: p.read_bytes() for p in assets.iterdir()}
    before = deepcopy(book)
    edition = epub.build_epub(book, tmp_path, tmp_path / "gallery.epub")
    with ZipFile(edition) as archive:
        assert [n for n in archive.namelist() if n.startswith("EPUB/images/")] == [
            "EPUB/images/page-1.jpg", "EPUB/images/page-3.jpg"]
        for n, src in enumerate([1, 1, 3], 1):
            root = ET.fromstring(archive.read(f"EPUB/sheet-{n}.xhtml"))
            img = root.find(".//{*}img")
            assert img.get("src") == f"images/page-{src}.jpg"
            assert img.get("alt") == f"Panel {n}"
        member = "EPUB/images/page-1.jpg"
        pixels = archive.read(member)
        assert (pixels == originals["page-1.jpg"]) == (quality == "original")
        assert Image.open(BytesIO(pixels)).size == (720, 960)
        wrong = archive.read("EPUB/images/page-3.jpg")
    assert fidelity.verify(book, tmp_path, edition) == dict(images=3, blocks=3)
    with pytest.raises(fidelity.Mismatch, match="Illustration"):
        fidelity.verify(book, tmp_path, changed(edition, member, pixels, wrong))
    with pytest.raises(fidelity.Mismatch, match="Content"):
        fidelity.verify(book, tmp_path, changed(edition, "EPUB/sheet-2.xhtml", b"page-1.jpg", b"page-3.jpg"))
    assert before == book
    assert originals == {p.name: p.read_bytes() for p in assets.iterdir()}


def test_worker_encodes_once_and_keeps_the_selected_cover_separate(tmp_path, monkeypatch):
    book = album(tmp_path, "compact", custom=True)
    assets = tmp_path / "assets"
    originals = {p.name: p.read_bytes() for p in assets.iterdir()}
    calls = []
    encode = export_assets.optimized_image

    def record(path, quality):
        if quality != "original":
            calls.append(path.name)
        return encode(path, quality)

    monkeypatch.setattr(export_assets, "optimized_image", record)
    worker.prepare_exports(book, tmp_path, "both" if storage.tool_path("kepubify") else "epub")
    assert calls == ["page-1.jpg", "page-3.jpg"]
    assert book["validation"]["status"] == "passed"
    for path in (tmp_path / "exports").glob("*.epub"):
        with ZipFile(path) as archive:
            assert archive.read("EPUB/images/cover.jpg") == (tmp_path / "assets/cover.jpg").read_bytes()
            assert "EPUB/images/page-2.jpg" not in archive.namelist()
            assert len(archive.read("EPUB/images/page-1.jpg")) < len(archive.read("EPUB/images/cover.jpg"))
    assert originals == {p.name: p.read_bytes() for p in assets.iterdir()}


@pytest.mark.parametrize("direction", ["ltr", "rtl"])
def test_identical_spread_halves_still_open_on_the_requested_side(tmp_path, direction):
    book = album(tmp_path)
    book["settings"]["page_direction"] = direction
    rows = []
    for page_number in (1, 2):
        for side in ("left", "right"):
            name = f"page-{page_number}-{side}.png"
            Image.new("RGB", (320, 480), "white").save(tmp_path / "assets" / name)
            rows.append(dict(type="image", id=name, src=name, source_page=page_number, text=""))
    book["chapters"][0]["blocks"] = rows
    publication = epub.build_epub(book, tmp_path, tmp_path / "blank.epub")
    paths = [publication]
    if storage.tool_path("kepubify"):
        paths.append(epub.build_kepub(publication, tmp_path / "blank.kepub.epub"))
    for path in paths:
        assert fidelity.verify(book, tmp_path, path)["images"] == 4
        sides = ["left", "right"] if direction == "ltr" else ["right", "left"]
        for page_number in (1, 2):
            for i, side in enumerate(sides):
                target = screens.source_target(path, page_number, side)
                assert target.split("#")[0] == f"EPUB/sheet-{page_number * 2 - 1 + i}.xhtml"


def test_distinct_equal_size_images_and_duplicate_captions(tmp_path):
    book = album(tmp_path)
    images = tmp_path / "assets"
    # Different colors, identical dimensions and byte counts.
    for index, color in enumerate(("red", "blue", "red"), 1):
        target = images / f"art-{index}.png"
        Image.new("RGB", (400, 300), color).save(target, compress_level=0)
        book["chapters"][0]["blocks"][index-1].update(src=target.name, text=f"Plate {index}")
    assert len({p.stat().st_size for p in images.glob("*.png")}) == 1
    path = epub.build_epub(book, tmp_path, tmp_path / "plates.epub")
    assert fidelity.verify(book, tmp_path, path)["images"] == 3
    with ZipFile(path) as archive:
        doc = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
        assert [item.get("src") for item in doc.findall(".//{*}img")] == [
            "images/art-1.png", "images/art-2.png", "images/art-1.png"]
        assert [item.text for item in doc.findall(".//{*}figcaption")] == ["Plate 1", "Plate 2", "Plate 3"]
        assert archive.read("EPUB/images/art-1.png") == (images / "art-1.png").read_bytes()
