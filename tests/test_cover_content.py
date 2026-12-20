"""A map chosen for the cover still belongs at its printed contents destination."""
import base64
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
from PIL import Image, ImageDraw

from backend import storage
from test_api import client, wait_book


def map_pdf():
    with pymupdf.open() as doc:
        for _ in range(4):
            doc.new_page(width=500, height=700)
        titles = ["Contents", "Harbour map", "The quay", "Lighthouse"]
        page = doc[0]
        page.insert_text((55, 85), "Contents", fontsize=22)
        for target, title in enumerate(titles[1:], 1):
            y = 85 + 55 * target
            page.insert_text((55, y), title, fontsize=11)
            page.insert_text((430, y), str(target), fontsize=11)
            page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(53, y - 14, 465, y + 3),
                              "page": target})
        image = Image.new("RGB", (500, 700), "#134362")
        draw = ImageDraw.Draw(image)
        draw.polygon([(0, 0), (360, 0), (405, 250), (110, 200), (320, 500), (0, 700)], fill="#f4dc99")
        draw.line([(60, 575), (120, 120), (380, 200)], fill="#283380", width=8)
        raster = BytesIO()
        image.save(raster, "PNG")
        doc[1].insert_image(doc[1].rect, stream=raster.getvalue())
        for n in (2, 3):
            doc[n].insert_text((55, 120), f"Page {n+1}. The traveller recorded every detail of the long journey.",
                               fontsize=11)
        doc.set_toc([[1, title, n] for n, title in enumerate(titles, 1)])
        return doc.tobytes(deflate=True)


def test_later_cover_keeps_map_in_reading_order_and_linked_from_contents(client):
    uploaded = client.post("/api/books", files={"file": ("map.pdf", map_pdf(), "application/pdf")},
                           data={"settings": '{"cover_page":2}'}).raise_for_status()
    book = wait_book(client, uploaded.json()["id"])
    url = "/api/books/" + book["id"]
    assert book["validation"]["status"] == "passed"
    assert set(book["exports"]) == ({"epub", "kepub"} if storage.tool_path("kepubify") else {"epub"})
    assert book["cover"] == {"source": "pdf", "page": 2}
    contents, chart, quay, lighthouse = book["chapters"]
    assert [b["target_page"] for b in contents["blocks"] if b["type"] == "toc-entry"] == [2, 3, 4]
    assert chart["title"] == "Harbour map"
    assert [b["src"] for b in chart["blocks"]] == ["page-2.jpg"]
    page_image = client.get(url + "/assets/page-2.jpg").raise_for_status().content
    cover = client.get(url + "/assets/cover.jpg").raise_for_status().content

    for fmt, download in book["exports"].items():
        with ZipFile(BytesIO(client.get(download).raise_for_status().content)) as archive:
            nav = ET.fromstring(archive.read("EPUB/nav.xhtml"))
            titles = ["".join(a.itertext()) for a in nav.findall('.//{*}nav[@id="toc"]//{*}a')]
            assert titles == [c["title"] for c in (contents, chart, quay, lighthouse)], fmt
            first = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
            links = first.findall('.//{*}a[@class="toc-row"]')
            assert [a.get("href") for a in links] == [f"chapter-{p}.xhtml#page-{p}" for p in (2, 3, 4)]
            second = ET.fromstring(archive.read("EPUB/chapter-2.xhtml"))
            assert second.find('.//*[@id="page-2"]') is not None
            assert [img.get("src") for img in second.findall(".//{*}img")] == ["images/page-2.jpg"]
            assert archive.read("EPUB/images/page-2.jpg") == page_image
            assert archive.read("EPUB/images/cover.jpg") == cover

        def preview(source):
            request = dict(format=fmt, version=book["updated_at"], size="compact", source=source)
            return client.post(url + "/screen", json=request).raise_for_status().json()

        toc = preview(1)
        destination = preview(2)
        assert toc["screen"] < destination["screen"]
        assert destination["screen"] in {link["screen"] for link in toc["links"]}
        # The dark sea covers a substantial part of the map, unlike a text page.
        with Image.open(BytesIO(base64.b64decode(destination["image"].split(",")[1]))) as pixels:
            assert sum(pixels.histogram()[:120]) > pixels.width * pixels.height * 0.1
    assert client.get(url).json() == book
