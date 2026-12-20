"""Convert Iqra's built-in samples in a temporary library and check both downloads."""
from __future__ import annotations

import argparse
from io import BytesIO
from itertools import accumulate
import os
from pathlib import Path
import resource
import sys
import tempfile
import time
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageStat
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIZES = [(320, 700), (360, 740), (480, 640), (600, 800), (720, 480), (758, 1024),
         (1072, 1448), (1264, 1680)]
GRAPHICS = {'comic', 'manga'}


def check_blocks(key, story, pdf, book):
    """Compare every printed body word, excluding the running header and folio."""
    assert book['metadata']['title'] == pdf.metadata['title'] == story.title, 'title'
    assert book['metadata']['author'] == 'Iqra Studio', 'author'
    assert book['stats']['ocr_pages'] == 0, 'unnecessary recognition'
    chapters = book['chapters']
    pages = range(1, len(pdf) + 1)
    assert {b['source_page'] for c in chapters for b in c['blocks']} == set(pages), 'page coverage'
    if key in GRAPHICS:
        assert [b['source_page'] for c in chapters for b in c['blocks']] == list(pages), 'panel order'
        return 0, 0

    assert [c['title'] for c in chapters[1:]] == [title for title, _ in story.chapters], 'headings'
    assert pdf.get_toc() == [[1, c['title'], c['source_page']] for c in chapters[1:]], 'bookmarks'
    for page in list(pdf)[1:]:
        lines = page.get_text().splitlines()
        if lines[0] == story.title.upper():
            lines.pop(0)
        assert lines.pop() == str(page.number), 'sample folio'
        saved = [b['text'] for c in chapters for b in c['blocks'] if b['source_page'] == page.number + 1]
        assert ' '.join(lines).split() == ' '.join(saved).split(), f'PDF text on page {page.number + 1}'

    # Count both extra and missing boundaries, even when the total number matches.
    def breaks(paragraphs):
        return set(accumulate(len(p.split()) for p in paragraphs))

    extra = missing = 0
    for chapter, (title, expected) in zip(chapters[1:], story.chapters):
        paragraphs = [b['text'] for b in chapter['blocks']
                      if b['type'] == 'paragraph' and b['source_page'] == chapter['source_page']
                      and not b['text'].startswith('CHAPTER ')]
        assert ' '.join(expected).split() == ' '.join(paragraphs).split(), f'chapter text in {title}'
        if key in ('arabic', 'jawi'):
            assert paragraphs == expected, f'RTL paragraphs in {title}'
        extra += len(breaks(paragraphs) - breaks(expected))
        missing += len(breaks(expected) - breaks(paragraphs))
    return extra, missing


def check_art(page, image_bytes):
    """A global similarity score can hide a missing caption in one corner."""
    scale = 1800 / max(page.rect.width, page.rect.height)
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    reference = Image.frombytes('RGB', (pixels.width, pixels.height), pixels.samples)
    with Image.open(BytesIO(image_bytes)) as actual:
        assert actual.size == reference.size, 'export dimensions'
        diff = ImageChops.difference(reference, actual.convert('RGB'))
        w, h = actual.size
        for y in range(4):
            for x in range(3):
                region = diff.crop((x*w//3, y*h//4, (x+1)*w//3, (y+1)*h//4))
                assert max(ImageStat.Stat(region).mean) < 5, f'art page {page.number + 1} tile {x},{y}'


def check_archive(key, pdf, book, data, kepub):
    """Read the actual spine and require contents links to reach the expected chapters."""
    graphic = key in GRAPHICS
    language = {'arabic': 'ar', 'jawi': 'ms-Arab'}.get(key, 'en')
    direction = 'rtl' if key in ('arabic', 'jawi', 'manga') else 'ltr'
    with ZipFile(BytesIO(data)) as archive:
        def xml(name):
            return ET.fromstring(archive.read('EPUB/' + name))
        package = xml('package.opf')
        assert package.find('.//{*}language').text == language, 'language'
        assert package.find('.//{*}title').text == book['metadata']['title'], 'package title'
        spine = package.find('{*}spine')
        assert spine.get('page-progression-direction', 'ltr') == direction, 'turn direction'
        manifest = {n.get('id'): n.get('href') for n in package.find('{*}manifest')}
        order = [manifest[item.get('idref')] for item in spine]
        assert len(order) == (len(pdf) if graphic else len(book['chapters'])), 'extra or missing sheet'
        links = xml('nav.xhtml').findall('.//{*}nav[@id="toc"]//{*}a')
        titles = [c['title'] for c in book['chapters'][0 if graphic else 1:]]
        assert [''.join(link.itertext()) for link in links] == titles, 'contents titles'
        assert [link.get('href') for link in links] == order[1:len(titles)+1], 'contents destinations'
        for index, filename in enumerate(order):
            doc = xml(filename)
            if kepub:
                assert doc.find('.//{*}span[@class="koboSpan"]') is not None, f'missing spans in {filename}'
            if not index or graphic:
                image, = doc.findall('.//{*}img')
                check_art(pdf[index], archive.read('EPUB/' + image.get('src')))
            else:
                printed = [''.join(node.itertext()) for node in doc.iter()
                           if node.tag.split('}')[-1] in ('h1', 'h2', 'p', 'figcaption')]
                saved = [b['text'] for b in book['chapters'][index]['blocks'] if b['text']]
                assert printed == saved, f'changed paragraph or heading in {filename}'


def check_displays(key, data):
    """Return grayscale screen digests for direct EPUB to KEPUB comparison."""
    screens = []
    with ZipFile(BytesIO(data)) as archive:
        nav = ET.fromstring(archive.read('EPUB/nav.xhtml'))
        links = nav.findall(".//{*}nav[@{http://www.idpf.org/2007/ops}type='page-list']//{*}a")
        targets = ['EPUB/' + a.get('href') for a in links]
        assert targets, 'missing source page list'
    with pymupdf.open(stream=data, filetype='epub') as reader:
        for width, height in SIZES:
            reader.layout(width=width, height=height, fontsize=16)
            for target in targets:
                # Fixed sheets use their unique spine document. Some engines
                # resolve a fragment on a full-screen image to the next sheet.
                href = target.partition('#')[0] if key in GRAPHICS else target
                number = reader.resolve_link(href)[0]
                assert 0 <= number < len(reader), (key, width, height, href)
                if key in GRAPHICS:
                    assert number == int(target.rsplit('-', 1)[1]) - 1, (key, href)
            if key in GRAPHICS:
                assert len(reader) == 4, 'illustrated screen count'
            for index, page in enumerate(reader):
                if not index or key in GRAPHICS:
                    image, = page.get_image_info()
                    rect = pymupdf.Rect(image['bbox'])
                    assert -1 <= rect.y0 < rect.y1 <= height + 1, 'vertical clipping'
                    assert -1 <= rect.x0 < rect.x1 <= width + 1, 'horizontal clipping'
                    assert abs(rect.x0 + rect.x1 - width) <= 1, 'off-center sheet'
                    assert abs(rect.width / rect.height - 2/3) < .002, 'distortion'
                elif index == 1:
                    assert page.get_text().strip(), 'blank opening after cover'
                screens.append(page.get_pixmap(colorspace=pymupdf.csGRAY).digest)
    return screens


def completed_book(client, response):
    response.raise_for_status()
    url = '/api/books/' + response.json()['id']
    timeout = time.monotonic() + 480
    while True:
        book = client.get(url).raise_for_status().json()
        if book['status'] not in {'queued', 'processing', 'exporting'}:
            break
        if time.monotonic() > timeout:
            raise TimeoutError(book['stage'])
        time.sleep(.1)
    assert book['status'] == 'ready' and not book['error'], book.get('error')
    report = book['validation']
    assert report['engine'] == 'EPUBCheck' and report['status'] == 'passed', report
    assert sum('0 fatals / 0 errors / 0 warnings' in msg for msg in report['messages']) == 2, report
    blocks = [b for c in book["chapters"] for b in c["blocks"]]
    expected = dict(blocks=len(blocks), images=sum(b["type"] == "image" for b in blocks))
    assert report["content"] == {"epub": expected, "kepub": expected}, report
    return book, client.get(url + '/source').raise_for_status().content


def check_sample(client, key, story, save_to):
    start = time.monotonic()
    book, source = completed_book(client, client.post('/api/demo', params={'sample': key}))
    elapsed = time.monotonic() - start
    files = {'pdf': source}
    with pymupdf.open(stream=files['pdf'], filetype='pdf') as pdf:
        extra, missing = check_blocks(key, story, pdf, book)
        for fmt, suffix in [('epub', 'epub'), ('kepub', 'kepub.epub')]:
            data = client.get(book['exports'][fmt]).raise_for_status().content
            check_archive(key, pdf, book, data, fmt == 'kepub')
            screens = check_displays(key, data)
            if fmt == 'epub':
                reference = screens
            else:
                assert screens == reference, 'EPUB and KEPUB rendered differently'
            files[suffix] = data
    if save_to:
        for suffix, data in files.items():
            (save_to / f'{key}.{suffix}').write_bytes(data)
    print(f'{key:8}  {elapsed:5.1f}s  {len(screens):3} matching screens  '
          f'paragraph breaks +{extra} -{missing}', flush=True)
    return extra, missing, elapsed


def save_note_example(client, directory):
    """An additional linked-note fixture for hardware checks. The eight stories have no notes."""
    with pymupdf.open() as pdf:
        title = 'The Lighthouse Postcard'
        pdf.set_metadata({'title': title, 'author': 'Iqra Studio'})
        cover = pdf.new_page(width=432, height=648)
        cover.draw_rect(cover.rect, fill=(.1, .3, .5))
        cover.insert_text((60, 200), title, fontsize=26, color=(1, 1, 1))
        cover.insert_text((60, 250), 'Iqra Studio', fontsize=15, color=(1, 1, 1))
        page = pdf.new_page(width=432, height=648)
        page.insert_text((42, 90), 'A letter from shore', fontsize=20)
        lead = 'On Tuesday, a postcard arrived from the lighthouse'
        right = 42 + pymupdf.get_text_length(lead, fontsize=12)
        page.insert_text((42, 150), lead, fontsize=12)
        page.insert_text((right, 145), '1', fontsize=7)
        page.insert_text((right+4, 150), '.', fontsize=12)
        page.insert_text((42, 167), 'It was addressed to a gull named June.', fontsize=12)
        page.insert_text((42, 205), 'June put the note in a bottle and sent it back with the tide.', fontsize=12)
        page.insert_text((42, 510), '1', fontname='hebo', fontsize=9)
        page.insert_text((48, 510), ' The keeper counted seven red flashes.', fontsize=9)
        pdf.set_toc([[1, 'A letter from shore', 2]])
        upload = {'file': ('note.pdf', pdf.tobytes(), 'application/pdf')}
    book, source = completed_book(client, client.post('/api/books', files=upload))
    (directory / 'note.pdf').write_bytes(source)
    for fmt, suffix in [('epub', 'epub'), ('kepub', 'kepub.epub')]:
        data = client.get(book['exports'][fmt]).raise_for_status().content
        with ZipFile(BytesIO(data)) as archive:
            xml = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
            links = {a.get('href') for a in xml.findall('.//{*}a')}
            assert {'#note-2-1', '#ref-note-2-1'} <= links, 'footnote or return link missing'
        check_displays('note', data)
        (directory / f'note.{suffix}').write_bytes(data)
    print('Additional footnote fixture validated in both formats.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save-to', type=Path, help='Create a new directory with the checked PDFs and books.')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without Python optimization to enable checks.')
    # Set this before importing the backend. Both the API and its worker
    # processes must see exactly the same new, empty library.
    with tempfile.TemporaryDirectory(prefix='iqra-check-') as tmp:
        os.environ['IQRA_DATA_DIR'] = tmp
        os.environ.pop('FOLIO_DATA_DIR', None)
        from backend import main as studio
        from backend.demo import SAMPLES
        from backend.storage import BOOKS
        assert BOOKS.parent == Path(tmp).resolve(), 'unsafe library location'
        with TestClient(studio.app) as client:
            health = client.get('/api/health').raise_for_status().json()
            if not health['epubcheck'] or not health['kepubify']:
                parser.error('Install EPUBCheck and kepubify first. See README.md for setup.')
            if args.save_to:
                try:
                    args.save_to.mkdir()
                except OSError as exc:
                    parser.error(f'Cannot create the output directory: {exc}')
            extra = missing = 0
            seconds = 0
            for key, story in SAMPLES.items():
                try:
                    plus, minus, elapsed = check_sample(client, key, story, args.save_to)
                except Exception as exc:
                    raise RuntimeError(f'{key} failed: {exc}') from exc
                extra += plus
                missing += minus
                seconds += elapsed
            if args.save_to:
                from scripts.device_log import write_log
                save_note_example(client, args.save_to)
                write_log(args.save_to)
                print(f'Checked files saved in {args.save_to}.')
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        mib = peak / (1024**2 if sys.platform == 'darwin' else 1024)
        print(f'{len(SAMPLES)*2} validated exports at {len(SIZES)} sizes. '
              f'Paragraph break differences +{extra} -{missing}.')
        print(f'Sample conversions {seconds:.1f}s. Peak child RSS {mib:.1f} MiB. '
              'Timings include generation and validation, exclude rendering.')


if __name__ == '__main__':
    main()
