import base64
import io

from PIL import Image
import pytest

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
