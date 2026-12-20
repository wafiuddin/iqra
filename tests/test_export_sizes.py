"""Estimate saved editions without editing projects or creating exports."""
from pathlib import Path

from backend import epub, export_sizes, image_quality, main, storage
from test_api import client
from test_optimized_assets import album


def test_same_package_size_before_export_and_no_project_changes(tmp_path):
    book = album(tmp_path)
    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    report = export_sizes.report(book, tmp_path)
    assert report["current"] == {}
    assert files == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    sizes = report["estimates"]
    assert 0 < sizes["compact"]["epub"] < sizes["balanced"]["epub"] < sizes["original"]["epub"]
    for quality, estimates in sizes.items():
        book["settings"]["export_quality"] = quality
        output = epub.build_epub(book, tmp_path, tmp_path / f"{quality}.epub")
        # A small book has no sampling error. The timestamp can change the
        # DEFLATE length of the package metadata by a few bytes.
        assert abs(estimates["epub"] - output.stat().st_size) < 12
        assert estimates["kepub"] > 0


def test_long_image_collections_have_a_fixed_preview_cost(tmp_path, monkeypatch):
    book = album(tmp_path)
    images = [(Path(f"page-{i}.jpg"), 100_000 + i) for i in range(2, 1502)]
    images.append((Path("tiny.jpg"), 1024))
    images.append((Path("spread.png"), 150_000))
    samples = []

    def encode(path, quality):
        samples.append((path, quality))
        return b"t" * 60_000

    monkeypatch.setattr(image_quality, "optimized_image", encode)
    size = export_sizes._images(book, images, "compact")
    assert len(samples) == export_sizes.SAMPLE_LIMIT
    assert abs(size - 90_151_024) < 1000
    assert export_sizes._images(book, images, "original") == sum(n for path, n in images)
    assert len(samples) == export_sizes.SAMPLE_LIMIT


def test_pdf_cover_is_measured_separately_from_shared_body_sample(tmp_path, monkeypatch):
    book = album(tmp_path)
    book["cover"] = {"source": "pdf"}
    images = [(Path(f"page-{i}.jpg"), 100_000 + i) for i in range(2, 23)]
    images.append((Path("cover.jpg"), 850_000))
    sampled = {"balanced": [], "compact": []}

    def encode(path, quality):
        sampled[quality].append(path.name)
        return b"j" * 40_000 if path.name == "cover.jpg" else None

    monkeypatch.setattr(image_quality, "optimized_image", encode)
    balanced = export_sizes._images(book, images, "balanced")
    compact = export_sizes._images(book, images, "compact")
    assert sampled["compact"] == ["cover.jpg", *sampled["balanced"]]
    assert len(sampled["balanced"]) == export_sizes.SAMPLE_LIMIT
    assert balanced - compact == 810_000


def test_legacy_downloads_hidden_files_and_old_tabs(client, monkeypatch):
    book = main.new_book("harbour.pdf", main.Settings().model_dump())
    directory = storage.book_dir(book["id"])
    book.update(album(directory), status="ready")
    book["id"] = directory.name
    book["settings"].pop("export_quality")
    book["exports"] = {}
    assert export_sizes.report(book, directory)["quality"] == "balanced"
    book["exports"] = {"epub": "available"}
    folder = directory / "exports"
    folder.mkdir()
    path = epub.build_epub(dict(book, settings=dict(book["settings"], export_quality="original")),
                           directory, folder / "book.epub")
    (folder / "book.kepub.epub").write_bytes(b"obsolete")
    storage.save_book(book)
    url = "/api/books/" + book["id"] + "/export-sizes"
    params = {"updated_at": book["updated_at"]}
    report = client.get(url, params=params).raise_for_status().json()
    assert report["current"] == {"epub": path.stat().st_size}
    assert report["quality"] == "original"
    assert report["estimates"]["original"]["epub"] == path.stat().st_size
    assert storage.read_book(book["id"]) == book
    assert client.get(url, params={"updated_at": "stale"}).status_code == 409

    # Simulate a new edition between the snapshot and the response.
    def change(saved, root):
        storage.save_book(dict(saved))
        return report

    monkeypatch.setattr(export_sizes, "report", change)
    assert client.get(url, params=params).status_code == 409
    book["status"] = "exporting"
    storage.save_book(book)
    assert client.get(url).status_code == 409
