"""Publisher artwork is an image asset, not an inferred heading or rewritten logo."""
import io
import time
import zipfile
from xml.etree import ElementTree as ET

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pydantic import ValidationError

from backend import main, storage
from backend.models import Block

X = '{http://www.w3.org/1999/xhtml}'
MARK_ALT = 'LANTERN PRESS publisher mark'


def original_mark():
    image = Image.new('RGB', (600, 180), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle((15, 25, 145, 155), fill='#176b63')
    draw.polygon([(35, 57), (76, 70), (76, 130), (35, 117)], fill='white')
    draw.polygon([(85, 70), (126, 57), (126, 117), (85, 130)], fill='#e9e4f2')
    draw.text((172, 62), 'LANTERN PRESS', fill='#302d40', font_size=32)
    draw.text((175, 108), 'ORIGINAL TEST PUBLISHER', fill='#302d40', font_size=17)
    data = io.BytesIO()
    image.save(data, 'PNG')
    return data.getvalue()


def wait_ready(client, id_):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        response = client.get('/api/books/' + id_)
        assert response.status_code == 200
        book = response.json()
        if book['status'] not in main.BUSY:
            assert not book.get('error'), book.get('error')
            return book
        time.sleep(.1)
    pytest.fail('Publisher-mark fixture did not finish within 90 seconds')


@pytest.fixture
def publisher_book(tmp_path, monkeypatch):
    data = tmp_path / 'library'
    monkeypatch.setenv('IQRA_DATA_DIR', str(data))
    monkeypatch.setenv('FOLIO_DATA_DIR', str(data))
    monkeypatch.setenv('PYTHONPYCACHEPREFIX', str(tmp_path / 'pycache'))
    monkeypatch.setattr(storage, 'DATA', data)
    monkeypatch.setattr(storage, 'BOOKS', data / 'books')
    monkeypatch.setattr(main, 'BOOKS', data / 'books')
    mark = original_mark()
    source = pymupdf.open()
    page = source.new_page()
    page.insert_text((60, 100), 'The Lantern Atlas', fontsize=24)
    page.insert_text((60, 145), 'By Mira Tan', fontsize=14)
    page.insert_image(pymupdf.Rect(60, 210, 360, 300), stream=mark)
    page.insert_text((60, 345), 'An original title-page fixture with its original publisher artwork.', fontsize=12)
    source.set_metadata({'title': 'The Lantern Atlas', 'author': 'Mira Tan'})
    # Verify the fixture really contains these pixels in its source PDF.
    embedded = source.extract_image(page.get_images()[0][0])['image']
    with Image.open(io.BytesIO(mark)) as expected, Image.open(io.BytesIO(embedded)) as actual:
        assert actual.convert('RGB').tobytes() == expected.convert('RGB').tobytes()
    with TestClient(main.app) as client:
        response = client.post('/api/books', files={'file': ('publisher-source.pdf', source.tobytes(), 'application/pdf')},
                               data={'settings': '{"mode":"reflow","cover_page":null}'})
        source.close()
        assert response.status_code == 202, response.text
        book = wait_ready(client, response.json()['id'])
        # This stands in for the extractor's source crop. The exporter must copy it
        # exactly, not redraw the wordmark or turn its letters into heading text.
        asset = storage.book_dir(book['id']) / 'assets' / 'publisher-original.png'
        asset.write_bytes(mark)
        chapters = [{'id': 'title-page', 'title': 'The Lantern Atlas', 'source_page': 1, 'blocks': [
            {'id': 'title', 'type': 'heading', 'level': 1, 'text': 'The Lantern Atlas', 'source_page': 1},
            {'id': 'author', 'type': 'paragraph', 'text': 'By Mira Tan', 'source_page': 1},
            {'id': 'publisher', 'type': 'image', 'text': '', 'src': asset.name, 'alt': MARK_ALT,
             'image_role': 'publisher-mark', 'source_page': 1},
            {'id': 'publication', 'type': 'paragraph', 'text': 'Publication details follow the original publisher mark.', 'source_page': 1},
        ]}]
        saved = client.put('/api/books/' + book['id'], json={'chapters': chapters})
        assert saved.status_code == 200, saved.text
        yield client, saved.json(), mark, tmp_path
    for future in list(main.jobs.values()):
        future.result(timeout=120)


def test_publisher_role_only_accepts_image_blocks_and_preserves_legacy_images():
    image = {'id': 'mark', 'type': 'image', 'source_page': 1, 'src': 'publisher.png', 'image_role': 'publisher-mark'}
    assert Block.model_validate(image).model_dump()['image_role'] == 'publisher-mark'
    ordinary = dict(image)
    ordinary.pop('image_role')
    assert Block.model_validate(ordinary).image_role is None
    with pytest.raises(ValidationError):
        Block.model_validate(dict(image, type='heading', text='LANTERN PRESS'))
    with pytest.raises(ValidationError):
        Block.model_validate(dict(image, image_role='arbitrary-role'))
    with pytest.raises(ValidationError):
        Block.model_validate({key: value for key, value in image.items() if key != 'src'})


def test_publisher_mark_bytes_role_and_layout_survive_both_exports(publisher_book):
    client, book, original, directory = publisher_book
    book['chapters'][0]['blocks'][2]['alt'] = 'Original Lantern Press wordmark'
    edited = client.put('/api/books/' + book['id'], json={'chapters': book['chapters']})
    assert edited.status_code == 200, edited.text
    assert edited.json()['chapters'][0]['blocks'][2]['image_role'] == 'publisher-mark'
    formats = 'both' if storage.tool_path('kepubify') else 'epub'
    assert client.post('/api/books/' + book['id'] + '/export', json={'format': formats}).status_code == 202
    exported = wait_ready(client, book['id'])
    assert exported['validation']['status'] == 'passed', exported['validation']
    if storage.epubcheck_paths():
        assert exported['validation']['engine'] == 'EPUBCheck'
        zeros = [line for line in exported['validation']['messages'] if '0 fatals / 0 errors / 0 warnings' in line]
        assert len(zeros) == (2 if formats == 'both' else 1), exported['validation']
    body_text = {}
    for format_, url in exported['exports'].items():
        download = client.get(url)
        assert download.status_code == 200
        path = directory / ('publisher.' + format_ + '.epub')
        path.write_bytes(download.content)
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            root = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
            figures = root.findall('.//' + X + 'figure[@class="publisher-mark"]')
            assert len(figures) == 1
            # Kobo adds reading-position spans around images.
            image = figures[0].find('.//' + X + 'img')
            assert image.get('alt') == 'Original Lantern Press wordmark'
            assert archive.read('EPUB/' + image.get('src')) == original
            headings = [''.join(node.itertext()) for node in root.iter() if node.tag in {X + 'h1', X + 'h2', X + 'h3'}]
            assert headings == ['The Lantern Atlas']
            body_text[format_] = ' '.join(''.join(root.find(X + 'body').itertext()).split())
            assert 'LANTERN PRESS' not in body_text[format_]
            assert 'Publication details follow the original publisher mark.' in body_text[format_]
        # A separate ebook renderer should keep the mark compact and the following
        # publication line on the same screen, rather than giving the logo a page.
        rendered = pymupdf.open(path)
        rendered.layout(width=480, height=640, fontsize=14)
        assert len(rendered) == 1
        assert 'Publication details follow the original publisher mark.' in rendered[0].get_text()
        images = rendered[0].get_image_info()
        assert len(images) == 1
        x0, y0, x1, y1 = images[0]['bbox']
        assert 20 < x1 - x0 < 480 * .7
        assert 5 < y1 - y0 < 640 * .25
        author = rendered[0].search_for('By Mira Tan')
        publication = rendered[0].search_for('Publication details')
        assert len(author) == len(publication) == 1
        assert y0 > author[0].y1
        assert y1 < publication[0].y0
        rendered.close()
    if formats == 'both':
        assert body_text['epub'] == body_text['kepub']
