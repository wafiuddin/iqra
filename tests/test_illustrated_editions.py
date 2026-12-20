"""Compare every illustrated source sheet with both packages and a second reader."""
from io import BytesIO
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from PIL import Image, ImageChops, ImageStat
import pymupdf
import pytest

from backend.demo import SAMPLES, create_demo_pdf
from backend.epub import build_epub, build_kepub, validate_epub
from backend.extract import extract_document
from backend.models import Settings
from backend.storage import tool_path


def extract(directory, **options):
    settings = Settings(**options).model_dump()
    source = directory / 'source.pdf'
    result = extract_document(str(source), str(directory / 'assets'), settings)
    return dict(result, id=uuid.uuid4().hex, settings=settings)


def spine(archive):
    package = ET.fromstring(archive.read('EPUB/package.opf'))
    manifest = {e.get('id'): 'EPUB/' + e.get('href') for e in package.find('{*}manifest')}
    reading_order = package.find('{*}spine')
    return package, [ET.fromstring(archive.read(manifest[e.get('idref')])) for e in reading_order]


def compare_sheet(page, image_bytes):
    # Measure each region independently so a page-wide mean cannot hide a
    # cropped caption, the wrong panel order or a missing edge of a drawing.
    with Image.open(BytesIO(image_bytes)) as exported:
        scale = 1800 / max(page.rect.width, page.rect.height)
        rendered = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        assert (rendered.width, rendered.height) == exported.size
        reference = Image.frombytes('RGB', exported.size, rendered.samples)
        difference = ImageChops.difference(exported.convert('RGB'), reference)
        w, h = exported.size
        for y in range(4):
            for x in range(3):
                region = difference.crop((x*w//3, y*h//4, (x+1)*w//3, (y+1)*h//4))
                assert max(ImageStat.Stat(region).mean) < 5, (page.number, x, y)
        return exported.size


@pytest.mark.parametrize('name,direction', [('comic', 'ltr'), ('manga', 'rtl')])
@pytest.mark.parametrize('quality', ['original', 'balanced', 'compact'])
def test_graphic_books_match_source_sheet_by_sheet(tmp_path, name, direction, quality):
    source = tmp_path / 'source.pdf'
    create_demo_pdf(source, name)
    book = extract(tmp_path, export_quality=quality)
    book['cover'] = dict(source='pdf', page=1)
    assert book['metadata']['title'] == SAMPLES[name].title
    assert book['metadata']['author'] == 'Iqra Studio'
    assert book['metadata']['language'] == 'en'
    assert book['page_progression'] == direction
    assert book['stats']['preserved_pages'] == 4
    assert book['stats']['ocr_pages'] == 0
    assert [b['source_page'] for c in book['chapters'] for b in c['blocks']] == [1, 2, 3, 4]
    epub = build_epub(book, tmp_path, tmp_path / 'illustrated.epub')
    paths = [epub]
    if tool_path('kepubify'):
        paths.append(build_kepub(epub, tmp_path / 'illustrated.kepub.epub'))
    for path in paths:
        report = validate_epub(path)
        assert report['status'] == 'passed', report['messages']
        if report['engine'] == 'EPUBCheck':
            assert '0 fatals / 0 errors / 0 warnings' in ' '.join(report['messages'])
        with pymupdf.open(source) as pdf, ZipFile(path) as archive:
            package, sheets = spine(archive)
            meta = {node.get('property'): node.text for node in package.findall('.//{*}meta')}
            assert meta['rendition:layout'] == 'pre-paginated' and meta['rendition:spread'] == 'none'
            assert package.find('{*}spine').get('page-progression-direction', 'ltr') == direction
            assert len(sheets) == len(pdf)
            for index, sheet in enumerate(sheets):
                assert sheet.get('lang') == 'en' and sheet.get('dir', 'ltr') == 'ltr'
                (image,) = sheet.findall('.//{*}img')
                assert not sheet.findall('.//{*}h1')
                expected = f'page-{index+1}.jpg' if index else 'cover.jpg'
                pixels = archive.read('EPUB/' + image.get('src'))
                saved = (tmp_path / 'assets' / expected).read_bytes()
                if quality == 'original' or (index == 0 and quality == 'balanced'):
                    assert pixels == saved
                else:
                    assert len(pixels) < len(saved)
                width, height = compare_sheet(pdf[index], pixels)
                viewport = sheet.find('.//{*}meta[@name="viewport"]')
                assert viewport.get('content') == f'width={width}, height={height}'
                if path != epub:
                    assert sheet.find('.//{*}span[@class="koboSpan"]') is not None
        # MuPDF does not honor object-fit on a stretched image. Check actual
        # geometry at reader, narrow phone and landscape aspect ratios.
        with pymupdf.open(path) as reader:
            for width, height in [(600, 800), (320, 700), (720, 480)]:
                reader.layout(width=width, height=height, fontsize=16)
                assert len(reader) == 4
                for page in reader:
                    (image,) = page.get_image_info()
                    rect = pymupdf.Rect(image['bbox'])
                    assert rect.width / rect.height == pytest.approx(2/3, abs=.002)
                    assert abs(rect.x0 + rect.x1 - width) <= 1
                    assert rect.width <= width + 1 and rect.height <= height + 1
                    assert rect.width >= width - 1 or rect.height >= height - 1


def test_unmarked_mixed_orientation_manual_direction_and_edited_caption(tmp_path):
    with pymupdf.open() as pdf:
        for w, h in [(320, 480), (480, 320), (400, 400)]:
            page = pdf.new_page(width=w, height=h)
            page.draw_rect((10, 10, w-10, h-10), color=(0, 0, 0), width=3)
        pdf.save(tmp_path / 'source.pdf')
    book = extract(tmp_path, mode='facsimile', page_direction='rtl', cover_page=None)
    assert book['page_progression'] is None
    with ZipFile(build_epub(book, tmp_path, tmp_path / 'pages.epub')) as archive:
        package, sheets = spine(archive)
        assert package.find('{*}spine').get('page-progression-direction') == 'rtl'
        sizes = [s.find('.//{*}meta[@name="viewport"]').get('content') for s in sheets]
        assert sizes == ['width=960, height=1440', 'width=1440, height=960', 'width=1200, height=1200']
    book['chapters'][0]['blocks'][1]['text'] = 'The landscape page.'
    with ZipFile(build_epub(book, tmp_path, tmp_path / 'captions.epub')) as archive:
        package, sheets = spine(archive)
        assert package.find('.//{*}meta[@property="rendition:layout"]').text == 'reflowable'
        assert sheets[0].find('.//{*}figcaption').text == 'The landscape page.'


def test_selected_range_has_no_added_cover_or_skipped_first_sheet(tmp_path):
    create_demo_pdf(tmp_path / 'source.pdf', 'comic')
    book = extract(tmp_path, start_page=2, end_page=3, cover_page=None)
    epub = build_epub(book, tmp_path, tmp_path / 'excerpt.epub')
    for path in ([epub, build_kepub(epub, tmp_path / 'excerpt.kepub.epub')] if tool_path('kepubify') else [epub]):
        with ZipFile(path) as archive:
            _, sheets = spine(archive)
            assert [s.find('.//{*}img').get('src') for s in sheets] == ['images/page-2.jpg', 'images/page-3.jpg']


def test_caption_on_an_original_cover_is_preserved(tmp_path):
    create_demo_pdf(tmp_path / 'source.pdf', 'comic')
    book = extract(tmp_path)
    book['chapters'][0]['blocks'][0]['text'] = 'The author’s handwritten dedication.'
    with ZipFile(build_epub(book, tmp_path, tmp_path / 'caption.epub')) as archive:
        package, sheets = spine(archive)
        assert package.find('.//{*}meta[@property="rendition:layout"]').text == 'reflowable'
        assert [e.text for sheet in sheets for e in sheet.findall('.//{*}figcaption')] == [
            'The author’s handwritten dedication.']


def test_full_page_art_does_not_force_the_following_prose_into_fixed_layout(tmp_path):
    create_demo_pdf(tmp_path / 'art.pdf', 'comic')
    with pymupdf.open(tmp_path / 'art.pdf') as pdf:
        page = pdf.new_page(width=432, height=648)
        page.insert_textbox((35, 50, 397, 592), 'After the end of the story we shared a pot of tea. ' * 12)
        pdf.save(tmp_path / 'source.pdf')
    book = extract(tmp_path)
    assert book['stats']['preserved_pages'] == 4
    assert book['stats']['ocr_pages'] == 0
    with ZipFile(build_epub(book, tmp_path, tmp_path / 'mixed.epub')) as archive:
        package, sheets = spine(archive)
        assert package.find('.//{*}meta[@property="rendition:layout"]').text == 'reflowable'
        assert 'shared a pot of tea' in ' '.join(sheets[-1].itertext())
        assert len([img for sheet in sheets for img in sheet.findall('.//{*}img')]) == 4


@pytest.mark.parametrize("variant", ["repeated", "only", "independent", "later"])
def test_only_one_opening_pdf_sheet_may_be_replaced_by_the_cover(tmp_path, variant):
    from copy import deepcopy

    create_demo_pdf(tmp_path / "source.pdf", "comic")
    book = extract(tmp_path, cover_page=2 if variant == "later" else 1)
    blocks = [b for chapter in book["chapters"] for b in chapter["blocks"]]
    expected = ["cover.jpg"] + [b["src"] for b in blocks]
    if variant == "only":
        blocks = blocks[:1]
        expected = ["page-1.jpg"]
    elif variant == "repeated":
        blocks.append(dict(blocks[0], id="repeated"))
        expected = ["cover.jpg", "page-2.jpg", "page-3.jpg", "page-4.jpg", "page-1.jpg"]
    elif variant == "independent":
        book["cover"] = {"source": "upload"}
    book["chapters"] = [dict(book["chapters"][0], blocks=blocks)]
    before = deepcopy(book)
    path = build_epub(book, tmp_path, tmp_path / "choice.epub")
    assert book == before
    with ZipFile(path) as archive:
        _, sheets = spine(archive)
        assert [s.find(".//{*}img").get("src") for s in sheets] == ["images/" + name for name in expected]
