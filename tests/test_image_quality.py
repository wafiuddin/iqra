"""Measure the actual JPEGs the reader will decode, including small print."""
from io import BytesIO

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageStat, JpegImagePlugin

from backend import image_quality


def page(mode="RGB"):
    image = Image.new(mode, (720, 960), "white")
    draw = ImageDraw.Draw(image)
    for y in range(0, 900, 150):
        color = "#3268b0" if y % 300 == 0 else "#ce8726"
        draw.rectangle((12, y + 12, 706, y + 148), outline=color, width=4)
        draw.ellipse((26, y + 18, 140, y + 142), fill=color, outline="black")
        for n in range(5):
            draw.text((156, y + 25 + n * 23), "Fine print, panel 12. A lighthouse keeper. " * 2,
                      fill="black", font_size=13)
    return image


@pytest.mark.parametrize("mode,export_mode", [("RGB", "RGB"), ("L", "L"), ("neutral", "L")])
def test_smaller_pages_keep_their_dimensions_and_fine_detail(tmp_path, mode, export_mode):
    source = page("L").convert("RGB") if mode == "neutral" else page(mode)
    path = tmp_path / "art.jpg"
    source.save(path, quality=94, subsampling=0)
    original = path.read_bytes()
    assert image_quality.optimized_image(path, "original") is None
    previous = len(original)
    for quality, limit in (("balanced", 4), ("compact", 5)):
        data = image_quality.optimized_image(path, quality)
        assert data and len(data) < previous
        previous = len(data)
        with Image.open(BytesIO(data)) as saved:
            assert saved.mode == export_mode and saved.size == source.size
            if export_mode == "RGB":
                assert JpegImagePlugin.get_sampling(saved) == 0
            diff = ImageChops.difference(source.convert("RGB"), saved.convert("RGB"))
            for y in range(0, 960, 240):
                for x in range(0, 720, 240):
                    assert max(ImageStat.Stat(diff.crop((x, y, x + 240, y + 240))).mean) < limit
    assert path.read_bytes() == original


def test_one_color_accent_must_not_be_discarded(tmp_path):
    path = tmp_path / "art.jpeg"
    image = page("L").convert("RGB")
    ImageDraw.Draw(image).rectangle((10, 910, 30, 930), fill="#c13a40")
    image.save(path, quality=94, subsampling=0)
    with Image.open(BytesIO(image_quality.optimized_image(path, "compact"))) as result:
        assert result.mode == "RGB"
        red, green, blue = result.getpixel((20, 920))
        assert red - max(green, blue) > 100


@pytest.mark.parametrize("case", ["tiny", "strip", "png", "corrupt", "faded", "compressed", "CMYK", "profile", "exif"])
def test_fragile_or_unsupported_assets_use_original_bytes(tmp_path, case):
    path = tmp_path / ("table.png" if case == "png" else "page.jpg")
    source = page()
    options = {"quality": 94, "subsampling": 0}
    if case == "tiny":
        source = Image.new("L", (256, 256), "black")
    elif case == "strip":
        source = source.crop((0, 0, 120, 960))
    elif case == "faded":
        source = source.convert("L").point(lambda value: 196 + value // 5)
    elif case == "compressed":
        options["quality"] = 65
    elif case == "CMYK":
        source = source.convert("CMYK")
    elif case == "profile":
        options["icc_profile"] = b"profile"
    elif case == "exif":
        options["exif"] = Image.Exif()
        options["exif"][274] = 6
    source.save(path, **options)
    if case == "corrupt":
        path.write_bytes(path.read_bytes()[:50000])
    original = path.read_bytes()
    for preset in ("balanced", "compact"):
        assert image_quality.optimized_image(path, preset) is None
    assert path.read_bytes() == original


def test_candidate_that_loses_one_caption_or_costs_more_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "page.jpg"
    page().save(path, quality=94, subsampling=0)
    save = Image.Image.save

    def missing_caption(image, stream, *args, **kwargs):
        damaged = image.copy()
        ImageDraw.Draw(damaged).rectangle((150, 20, 245, 47), fill="white")
        save(damaged, stream, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", missing_caption)
    assert image_quality.optimized_image(path, "compact") is None

    def larger_file(image, stream, *args, **kwargs):
        save(image, stream, *args, **kwargs)
        stream.write(bytes(path.stat().st_size))

    monkeypatch.setattr(Image.Image, "save", larger_file)
    assert image_quality.optimized_image(path, "balanced") is None


@pytest.mark.parametrize("reverse", [False, True])
def test_balanced_keeps_sparse_print_byte_identical(tmp_path, reverse):
    sheet = Image.new("L", (1000, 1400), "black" if reverse else "white")
    pen = ImageDraw.Draw(sheet)
    for top in range(30, 1370, 65):
        pen.text((45, top), "A distant light... 31 January 1942. " * 3, font_size=12,
                 fill="white" if reverse else "black")
    path = tmp_path / "minutes.jpg"
    sheet.save(path, quality=94)
    assert path.stat().st_size > image_quality.MIN_BYTES
    assert image_quality.optimized_image(path, "balanced") is None
    compact = image_quality.optimized_image(path, "compact")
    assert compact and len(compact) < path.stat().st_size
