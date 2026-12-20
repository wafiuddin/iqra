"""Output choices apply to the saved edition without re-extracting a PDF."""
from io import BytesIO
from zipfile import ZipFile

from backend import storage
from test_api import client, wait_book

FONT = "EPUB/fonts/NotoNaskhArabic-Regular.otf"


def test_quality_persists_across_export_and_preserves_saved_edition(client):
    doc = client.post("/api/demo?sample=jawi").raise_for_status().json()
    book = wait_book(client, doc["id"])
    assert book["settings"]["export_quality"] == "balanced"
    url = "/api/books/" + book["id"]
    original = client.get(url + "/source").content
    full = (storage.ROOT / "frontend/public/fonts/NotoNaskhArabic-Regular.otf").read_bytes()

    def font(data):
        with ZipFile(BytesIO(data)) as archive:
            return archive.read(FONT)

    assert len(font(client.get(book["exports"]["epub"]).content)) < len(full)
    assert client.post(url + "/export", json={"quality": "other"}).status_code == 422
    assert client.get(url).json() == book
    for quality in ("original", None, "compact"):
        options = {"format": "epub"}
        if quality:
            options["quality"] = quality
        client.post(url + "/export", json=options).raise_for_status()
        current = wait_book(client, doc["id"])
        assert not current["error"]
        assert current["settings"]["export_quality"] == (quality or "original")
        assert current["extraction_revision"] == book["extraction_revision"]
        assert current["chapters"] == book["chapters"]
        assert current["metadata"] == book["metadata"]
        stored = font(client.get(current["exports"]["epub"]).content)
        assert (stored == full) == (quality != "compact")
    assert client.get(url + "/source").content == original
