"""Optional double-page splits must retain every pixel and every other sheet."""
import base64
import json
from io import BytesIO
from zipfile import ZipFile

from PIL import Image, ImageChops
import pymupdf
import pytest

from backend import storage
from test_api import client, wait_book
from test_illustrated_editions import compare_sheet, spine


def spread_pdf(direction, rotation):
    """A landscape cover, a two-page spread and a portrait back page."""
    with pymupdf.open() as pdf:
        for width, angle in [(800, 0), (800, rotation), (400, 0)]:
            page = pdf.new_page(width=600 if angle else width, height=width if angle else 600)
            page.set_rotation(angle)
            # Draw in displayed coordinates so the left stays red after rotation.
            for column, color in enumerate([(.67, .10, .15), (.09, .15, .67)]):
                x = column * width / 2
                for y in (0, 200, 400):
                    panel = pymupdf.Rect(x+12, y+12, x+width/2-12, y+188)
                    page.draw_rect(panel * page.derotation_matrix, color=None, fill=color)
                    marker = pymupdf.Rect(x+25, y+25, x+80, y+45)
                    page.draw_rect(marker * page.derotation_matrix, color=None, fill=(1, 1, 1))
        preference = "R2L" if direction == "rtl" else "L2R"
        pdf.xref_set_key(pdf.pdf_catalog(), "ViewerPreferences", f"<</Direction/{preference}>>")
        return pdf.tobytes()


def images(book):
    return [(block["source_page"], block["src"]) for chapter in book["chapters"] for block in chapter["blocks"]]


def check_download(data, direction, expected, assets):
    with ZipFile(BytesIO(data)) as archive:
        package, sheets = spine(archive)
        assert package.find('.//{*}meta[@property="rendition:layout"]').text == "pre-paginated"
        assert package.find("{*}spine").get("page-progression-direction", "ltr") == direction
        assert len(sheets) == len(expected)
        for sheet, name in zip(sheets, expected):
            image, = sheet.findall(".//{*}img")
            assert image.get("src") == "images/" + name
            payload = archive.read("EPUB/" + image.get("src"))
            assert payload == assets[name]
            with Image.open(BytesIO(payload)) as art:
                viewport = sheet.find('.//{*}meta[@name="viewport"]')
                assert viewport.get("content") == f"width={art.width}, height={art.height}"


@pytest.mark.parametrize("direction,rotation", [("ltr", 0), ("rtl", 90)])
@pytest.mark.parametrize("quality", ["original", "balanced"])
def test_split_preview_order_and_undo_in_both_formats(client, direction, rotation, quality):
    source = spread_pdf(direction, rotation)
    upload = client.post("/api/books", files={"file": ("panels.pdf", source, "application/pdf")},
                         data={"settings": json.dumps({"export_quality": quality})})
    book = wait_book(client, upload.raise_for_status().json()["id"])
    url = "/api/books/" + book["id"]
    # A split may only change the chosen sheet. Keep the same JPEG bytes
    # as before in each preset, including any approved Balanced encoding.
    with ZipFile(BytesIO(client.get(book["exports"]["epub"]).content)) as before:
        last_page = before.read("EPUB/images/page-3.jpg")
    retry = url + "/page-retry"
    options = dict(mode="split", page=2, updated_at=book["updated_at"])
    assert book["settings"]["mode"] == "auto"
    assert book["page_progression"] == direction
    assert images(book) == [(1, "page-1.jpg"), (2, "page-2.jpg"), (3, "page-3.jpg")]
    original = client.get(url + "/assets/page-2.jpg").raise_for_status().content
    with pymupdf.open(stream=source, filetype="pdf") as pdf:
        compare_sheet(pdf[1], original)

    # Neither the selected landscape cover nor the portrait sheet may split.
    for number in (1, 3):
        assert client.post(retry, json=dict(options, page=number)).status_code == 409
    proposal = client.post(retry, json=options).raise_for_status().json()
    halves = ["page-2-left.png", "page-2-right.png"]
    ordered = halves if direction == "ltr" else halves[::-1]
    assert proposal["pages"] == [2]
    assert [(b["source_page"], b["src"]) for b in proposal["replacement"]] == [(2, name) for name in ordered]
    for name in halves:
        encoded = proposal["images"][name].split(",", 1)[1]
        with Image.open(BytesIO(base64.b64decode(encoded))) as thumb:
            r, _, b = thumb.convert("RGB").getpixel((thumb.width // 2, thumb.height // 2))
            assert (r > b) == ("left" in name)
    assert client.get(url).json() == book
    assert client.delete(retry + "/" + proposal["token"]).status_code == 204
    assert client.get(url).json() == book

    for invalid in [0, 100, 33.9]:
        assert client.post(retry, json=dict(options, split_percent=invalid)).status_code == 422
    percent = 38 if direction == "ltr" else 61
    options.update(split_percent=percent)
    preview = client.post(retry, json=options).raise_for_status().json()
    updated = client.post(retry + "/" + preview["token"]).raise_for_status().json()
    assert images(updated) == [(1, "page-1.jpg"), (2, ordered[0]), (2, ordered[1]), (3, "page-3.jpg")]
    assert updated["stats"]["pages"] == 3 and updated["stats"]["images"] == 4
    assert updated["validation"]["status"] == "passed"
    assert set(updated["exports"]) == ({"epub", "kepub"} if storage.tool_path("kepubify") else {"epub"})
    expected = ["cover.jpg", *ordered, "page-3.jpg"]
    assets = {name: client.get(url + "/assets/" + name).raise_for_status().content for name in expected}
    if quality == "original":
        assert last_page == assets["page-3.jpg"]
    assets["page-3.jpg"] = last_page
    with Image.open(BytesIO(original)) as sheet:
        for index, name in enumerate(halves):
            with Image.open(BytesIO(assets[name])) as half:
                assert half.format == "PNG"
                cut = sheet.width * percent // 100
                crop = sheet.crop((0 if not index else cut, 0, cut if not index else sheet.width, sheet.height))
                assert half.size == crop.size
                assert ImageChops.difference(half.convert("RGB"), crop.convert("RGB")).getbbox() is None
    for fmt, link in updated["exports"].items():
        check_download(client.get(link).raise_for_status().content, direction, expected, assets)
        options = dict(format=fmt, version=updated["updated_at"], source=2)
        def preview(**params):
            return client.post(url + "/screen", json={**options, **params}).raise_for_status().json()
        default = preview()
        assert default["screen"] == 2
        first, second = ("left", "right") if direction == "ltr" else ("right", "left")
        assert preview(side=first)["image"] == default["image"]
        other = preview(side=second)
        assert other["screen"] == 3 and other["image"] != default["image"]
        assert preview(side=second, screen=2)["image"] == default["image"]
        assert preview(side=second, source=3)["screen"] == 4
        assert client.post(url + "/screen", json=dict(options, side="middle")).status_code == 422
    assert client.get(url).json() == updated
    assert client.get(url + "/source").content == source
    restored = client.post(url + "/undo-rebuild").raise_for_status().json()
    assert restored["chapters"] == book["chapters"]
    assert client.get(url + "/assets/page-2.jpg").content == original


def test_direction_change_only_reorders_the_pair():
    from backend.spreads import ordered
    rows = [{"src": src, "source_page": n} for n, src in [
        (1, "page-1.jpg"), (2, "page-2-left.png"), (2, "page-2-right.png"), (3, "page-3.jpg")]]
    chapters = [{"blocks": rows}]
    rtl = ordered(chapters, "rtl")
    assert rtl[0]["blocks"] == [rows[0], rows[2], rows[1], rows[3]]
    assert ordered(rtl, "ltr") == chapters


@pytest.mark.parametrize("percent", [1, 37, 50, 62, 99])
def test_odd_width_split_keeps_every_column_once(tmp_path, percent):
    from backend.spreads import split

    (tmp_path/"assets").mkdir()
    file = tmp_path / "assets/page-3.jpg"
    Image.linear_gradient("L").rotate(90).resize((1001, 469)).convert("RGB").save(file)
    book = {"settings": {"page_direction": "ltr"}, "chapters": [{"blocks": [
        {"type": "image", "source_page": 3, "src": file.name}]}]}
    result = split(book, [3], tmp_path, tmp_path / "new", percent)
    with Image.open(file) as original:
        out = Image.new("RGB", original.size)
        x = 0
        for block in result["chapters"][0]["blocks"]:
            with Image.open(tmp_path / "new" / block["src"]) as part:
                out.paste(part, (x, 0))
                x += part.width
        assert x == original.width
        assert ImageChops.difference(out, original).getbbox() is None
