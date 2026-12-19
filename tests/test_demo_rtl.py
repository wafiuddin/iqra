"""Check the RTL samples from their original text through both ebook formats."""
from difflib import SequenceMatcher
import uuid
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import pytest

from backend.demo import SAMPLES, create_demo_pdf
from backend.epub import build_epub, build_kepub, validate_structure
from backend.extract import extract_document
from backend.models import Settings
from backend.storage import resolve_ocr_language, tool_path


@pytest.mark.parametrize('sample,language', [('arabic', 'ar'), ('jawi', 'ms-Arab')])
def test_searchable_rtl_story_matches_pdf_and_ebooks(tmp_path, sample, language):
    story = SAMPLES[sample]
    source = tmp_path / 'story.pdf'
    create_demo_pdf(source, sample)
    with pymupdf.open(source) as pdf:
        assert len(pdf) == 4
        assert pdf.xref_get_key(pdf.pdf_catalog(), 'Lang') == ('string', language)
        assert pdf.get_toc() == [[1, title, index] for index, (title, _) in enumerate(story.chapters, 2)]
        assert pdf[0].get_text().split() == f'{story.title} {story.description} Iqra Studio'.split()
        for index, (title, paragraphs) in enumerate(story.chapters, 1):
            expected = ' '.join([title, *paragraphs, str(index)])
            assert pdf[index].get_text().split() == expected.split()

    settings = Settings().model_dump()
    result = extract_document(str(source), str(tmp_path / 'assets'), settings)
    assert result['metadata'] == {'title': story.title, 'author': 'Iqra Studio',
                                  'language': language, 'description': story.description}
    assert result['stats']['ocr_pages'] == 0
    cover, *chapters = result['chapters']
    assert [block['type'] for block in cover['blocks']] == ['image']
    assert [chapter['title'] for chapter in chapters] == [title for title, _ in story.chapters]
    for index, (title, paragraphs) in enumerate(story.chapters):
        blocks = chapters[index]['blocks']
        assert {block['source_page'] for block in blocks} == {index + 2}
        assert [block['type'] for block in blocks] == ['heading'] + ['paragraph'] * len(paragraphs)
        assert [block['text'] for block in blocks] == [title, *paragraphs]

    book = dict(result, id=uuid.uuid4().hex, settings=settings)
    epub = build_epub(book, tmp_path, tmp_path / 'story.epub')
    check_edition(epub, story, language, tmp_path / 'assets' / 'cover.jpg')
    if tool_path('kepubify'):
        kepub = build_kepub(epub, tmp_path / 'story.kepub.epub')
        check_edition(kepub, story, language, tmp_path / 'assets' / 'cover.jpg')


def check_edition(path, story, language, cover):
    assert validate_structure(path) == []
    with pymupdf.open(path) as reader:
        for width, height in [(758, 1024), (720, 480), (320, 700)]:
            reader.layout(width=width, height=height, fontsize=16)
            (image,) = reader[0].get_image_info()
            rect = pymupdf.Rect(image['bbox'])
            assert 0 <= rect.y0 < rect.y1 <= height + 1
            assert abs(rect.x0 + rect.x1 - width) <= 1
            assert rect.width / rect.height == pytest.approx(2 / 3, abs=.002)
            assert reader[1].get_text().strip()
    with ZipFile(path) as archive:
        assert archive.read('EPUB/images/cover.jpg') == cover.read_bytes()
        package = ET.fromstring(archive.read('EPUB/package.opf'))
        spine = package.find('{*}spine')
        assert spine.get('page-progression-direction') == 'rtl'
        assert [item.get('idref') for item in spine] == ['cover-page', 'chapter-1', 'chapter-2', 'chapter-3']
        for index, (title, paragraphs) in enumerate(story.chapters, 1):
            page = ET.fromstring(archive.read(f'EPUB/chapter-{index}.xhtml'))
            assert page.get('lang') == language
            assert page.get('dir') == 'rtl'
            assert ''.join(page.find('.//{*}h1').itertext()) == title
            assert [''.join(p.itertext()) for p in page.findall('.//{*}p')] == paragraphs


@pytest.mark.parametrize('sample', ['arabic', 'jawi'])
def test_flattened_story_uses_automatic_ocr_and_preserves_paragraphs(tmp_path, sample):
    if not resolve_ocr_language('ara+jawi'):
        pytest.skip('Install the Arabic and Jawi models to compare automatic selection')
    story = SAMPLES[sample]
    create_demo_pdf(tmp_path / 'original.pdf', sample)
    with pymupdf.open(tmp_path / 'original.pdf') as original, pymupdf.open() as scan:
        for page in original:
            sheet = scan.new_page(width=page.rect.width, height=page.rect.height)
            pixels = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY, alpha=False)
            sheet.insert_image(sheet.rect, pixmap=pixels)
            assert not sheet.get_text()
        scan.set_metadata(original.metadata)
        scan.set_toc(original.get_toc())
        scan.xref_set_key(scan.pdf_catalog(), 'Lang', f'({story.language})')
        scan.save(tmp_path / 'scan.pdf', deflate=True)
    result = extract_document(str(tmp_path / 'scan.pdf'), str(tmp_path / 'assets'), Settings().model_dump())
    assert result['metadata']['language'] == story.language
    assert result['stats']['ocr_pages'] == 3
    assert {'ocr_review', 'rtl_review'} <= {note['code'] for note in result['warnings']}
    blocks = [block for chapter in result['chapters'] for block in chapter['blocks']]
    for page, (title, paragraphs) in enumerate(story.chapters, 2):
        rows = [b for b in blocks if b['source_page'] == page]
        assert [b['type'] for b in rows] == ['heading'] + ['paragraph'] * len(paragraphs)
        if rows[0]['text'] == title:
            assert rows[0]['level'] == 1
        source = ' '.join([title, *paragraphs])
        output = ' '.join(row['text'] for row in rows)
        # These are controlled scans. Allow recognition errors, but catch
        # swapped models, missing sentences and paragraphs in the wrong order.
        assert SequenceMatcher(None, source, output, autojunk=False).ratio() > .96
