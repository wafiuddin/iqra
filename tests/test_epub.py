import uuid
import zipfile
from xml.etree import ElementTree as ET

import pytest

from backend.demo import create_demo_pdf
from backend.epub import build_epub, build_kepub, validate_epub, validate_structure
from backend.extract import extract_document
from backend.models import Settings
from backend.storage import epubcheck_paths, tool_path


@pytest.fixture
def sample_book(tmp_path):
    source = tmp_path / 'source.pdf'
    create_demo_pdf(source)
    settings = Settings().model_dump()
    result = extract_document(str(source), str(tmp_path / 'assets'), settings)
    return dict(result, id=uuid.uuid4().hex, settings=settings), tmp_path


def test_epub_metadata_navigation_and_text_survive(sample_book):
    book, directory = sample_book
    path = build_epub(book, directory, directory / 'book.epub')
    assert validate_structure(path) == []
    with zipfile.ZipFile(path) as archive:
        assert archive.infolist()[0].filename == 'mimetype'
        assert archive.infolist()[0].compress_type == zipfile.ZIP_STORED
        package = ET.fromstring(archive.read('EPUB/package.opf'))
        assert package.find('{http://www.idpf.org/2007/opf}metadata/{http://purl.org/dc/elements/1.1/}title').text == 'The Moonlight Post Office'
        text = ' '.join(''.join(ET.fromstring(archive.read(name)).itertext()) for name in archive.namelist() if name.endswith('.xhtml'))
        for chapter in book['chapters']:
            assert chapter['title'] in text
            for block in chapter['blocks']:
                if block['type'] != 'image':
                    assert block['text'] in text
        assert 'cover-image' in archive.read('EPUB/package.opf').decode()


def test_epubcheck_accepts_export(sample_book):
    if not epubcheck_paths():
        pytest.skip('Run scripts/bootstrap_tools.py --with-validation for full EPUBCheck tests')
    book, directory = sample_book
    path = build_epub(book, directory, directory / 'book.epub')
    result = validate_epub(path)
    assert result['engine'] == 'EPUBCheck'
    assert result['status'] == 'passed', result['messages']
    assert any('0 fatals / 0 errors / 0 warnings' in message for message in result['messages']), result['messages']


def test_kepub_has_real_kobo_transform_and_unchanged_text(sample_book):
    if not tool_path('kepubify'):
        pytest.skip('Run scripts/bootstrap_tools.py for Kobo conversion tests')
    book, directory = sample_book
    epub = build_epub(book, directory, directory / 'book.epub')
    kepub = build_kepub(epub, directory / 'book.kepub.epub')
    assert validate_structure(kepub) == []
    if epubcheck_paths():
        result = validate_epub(kepub)
        assert result['status'] == 'passed', result['messages']
        assert any('0 fatals / 0 errors / 0 warnings' in message for message in result['messages']), result['messages']
    with zipfile.ZipFile(epub) as before, zipfile.ZipFile(kepub) as after:
        original = [name for name in before.namelist() if name.startswith('EPUB/chapter-') and name.endswith('.xhtml')]
        for name in original:
            a = ''.join(ET.fromstring(before.read(name)).find('{http://www.w3.org/1999/xhtml}body').itertext())
            b = ''.join(ET.fromstring(after.read(name)).find('{http://www.w3.org/1999/xhtml}body').itertext())
            assert ' '.join(a.split()) == ' '.join(b.split())
        assert any(b'koboSpan' in after.read(name) for name in original)


def test_edits_are_escaped_and_styles_survive(sample_book):
    book, directory = sample_book
    text = '<script>alert("x")</script> & deliberately bold'
    book['chapters'][0]['blocks'] = [{
        'id': 'edited', 'type': 'paragraph', 'source_page': 1, 'text': text,
        'runs': [{'text': '<script>alert("x")</script> & ', 'italic': True},
                 {'text': 'deliberately bold', 'bold': True}],
    }]
    path = build_epub(book, directory, directory / 'edited.epub')
    assert validate_structure(path) == []
    with zipfile.ZipFile(path) as archive:
        chapter = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
        ns = '{http://www.w3.org/1999/xhtml}'
        assert chapter.find('.//' + ns + 'script') is None
        assert chapter.find('.//' + ns + 'strong').text == 'deliberately bold'
        assert chapter.find('.//' + ns + 'em').text == '<script>alert("x")</script> & '
        assert text in ''.join(chapter.itertext())


def test_missing_image_fails_instead_of_silent_omission(sample_book):
    book, directory = sample_book
    book['chapters'][0]['blocks'].append({'id': 'missing', 'type': 'image', 'text': '', 'src': 'missing.png', 'source_page': 1})
    with pytest.raises(ValueError, match='Missing book image'):
        build_epub(book, directory, directory / 'missing.epub')


def test_facsimile_epubcheck_and_kobo(tmp_path):
    source = tmp_path / 'source.pdf'
    create_demo_pdf(source)
    settings = Settings(mode='facsimile').model_dump()
    result = extract_document(str(source), str(tmp_path / 'assets'), settings)
    book = dict(result, id=uuid.uuid4().hex, settings=settings)
    epub = build_epub(book, tmp_path, tmp_path / 'pages.epub')
    validation = validate_epub(epub)
    assert validation['status'] == 'passed', validation['messages']
    if epubcheck_paths():
        assert any('0 fatals / 0 errors / 0 warnings' in message for message in validation['messages']), validation['messages']
    if tool_path('kepubify'):
        kepub = build_kepub(epub, tmp_path / 'pages.kepub.epub')
        validation = validate_epub(kepub)
        assert validation['status'] == 'passed', validation['messages']
        if epubcheck_paths():
            assert any('0 fatals / 0 errors / 0 warnings' in message for message in validation['messages']), validation['messages']


def test_existing_chapter_heading_does_not_gain_duplicate_title(sample_book):
    book, directory = sample_book
    chapter = next(c for c in book['chapters'] if c['title'].lower() == 'a letter for the moon')
    book['chapters'] = [chapter]
    path = build_epub(book, directory, directory / 'headings.epub')
    with zipfile.ZipFile(path) as archive:
        document = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
        headings = [''.join(node.itertext()).strip().lower() for node in document.iter()
                    if node.tag in {'{http://www.w3.org/1999/xhtml}h1', '{http://www.w3.org/1999/xhtml}h2'}]
        assert headings.count('a letter for the moon') == 1


@pytest.mark.parametrize('edited_author,expected_role', [(False, 'edt'), (True, 'aut')])
def test_detected_editor_credit_keeps_its_role_unless_author_is_changed(sample_book, edited_author, expected_role):
    book, directory = sample_book
    book['metadata']['author'] = 'Amelia Hart and Noah Stone'
    book['metadata_detection'] = {'author': {'value': book['metadata']['author'], 'role': 'editor'}}
    if edited_author:
        book['metadata']['author'] = 'A Different Writer'
    output = build_epub(book, directory, directory / 'credit.epub')
    with zipfile.ZipFile(output) as archive:
        package = ET.fromstring(archive.read('EPUB/package.opf'))
        role = package.find('.//{http://www.idpf.org/2007/opf}meta[@property="role"]')
        assert role.text == expected_role
        assert role.get('refines') == '#creator'


def test_superscript_reference_is_preserved_without_invented_links(sample_book):
    book, directory = sample_book
    book['chapters'] = [{'id': 'note-sample', 'title': 'A note', 'source_page': 2, 'blocks': [
        {'id': 'reference', 'type': 'paragraph', 'source_page': 2, 'text': 'A reference1 remains readable.',
         'runs': [{'text': 'A reference'}, {'text': '1', 'superscript': True}, {'text': ' remains readable.'}]}]}]
    output = build_epub(book, directory, directory / 'superscript.epub')
    with zipfile.ZipFile(output) as archive:
        document = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
        sup = document.find('.//{http://www.w3.org/1999/xhtml}sup')
        assert sup.text == '1'
        assert document.find('.//{http://www.w3.org/1999/xhtml}a') is None
        assert 'A reference1 remains readable.' in ''.join(document.itertext())
