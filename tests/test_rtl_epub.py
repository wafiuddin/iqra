"""Synthetic mixed-script EPUBs: direction is layout, never Unicode reversal."""
import posixpath
import uuid
import zipfile
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

import pytest
import pymupdf
from PIL import Image

from backend.epub import book_css, build_epub, build_kepub, is_rtl_language, validate_epub, validate_structure
from backend.models import Settings
from backend.storage import epubcheck_paths, tool_path

X = '{http://www.w3.org/1999/xhtml}'
O = '{http://www.idpf.org/2007/opf}'
D = '{http://purl.org/dc/elements/1.1/}'
E = '{http://www.idpf.org/2007/ops}'
JAWI = 'ايني بوکو مليايو. PDF 2026 دان EPUB.'
ARABIC = 'هذه جملة عربية مع PDF 2026 ورقم ١٢٣.'
LATIN = 'A Latin paragraph keeps ISBN 978-1-2345-6789-0 and punctuation (2026).'
REFERENCE = 'ايني چاتتن1 دالم بوکو.'
NOTE = '1 چاتتن اصل دالم بوکو. Note 2026.'


@pytest.mark.parametrize('language', [
    'ms-Arab', 'ms-Arab-MY', 'MS-aRaB', 'und-Arab', 'az-Arab', 'pa-Arab-PK',
    'ar', 'ar-EG', 'fa', 'he', 'ur', 'ps', 'sd', 'ug', 'yi', 'dv', 'ckb', 'syr', 'nqo', 'ff-Adlm',
])
def test_rtl_language_or_explicit_script(language):
    assert is_rtl_language(language)


@pytest.mark.parametrize('language', [
    'en', 'ms', 'id', 'ms-Latn', 'ar-Latn', 'he-Latn', 'fa-Cyrl', 'az',
    'en-u-nu-arab', 'en-x-Arab', 'ms-MY-x-Arab', 'x-Arab',
])
def test_explicit_ltr_script_and_non_script_subtags_do_not_enable_rtl(language):
    assert not is_rtl_language(language)


def synthetic_book(tmp_path, language, cover=True):
    assets = tmp_path / 'assets'
    assets.mkdir(exist_ok=True)
    Image.new('RGB', (120, 180), '#ddeaf0').save(assets / 'cover.jpg')
    Image.new('RGB', (160, 80), '#f2c8a5').save(assets / 'illustration.png')
    return {
        'id': uuid.uuid4().hex,
        'metadata': {'title': 'بوکو باچاءن / Reading book', 'author': 'Mira Tan',
                     'language': language, 'description': 'چريتا ڤينديق. A short story.'},
        'settings': Settings(alignment='left', cover_page=None).model_dump(),
        'cover': {'source': 'upload' if cover else 'none'},
        'chapters': [
            {'id': 'contents', 'title': 'کندوڠن', 'source_page': 1, 'blocks': [
                {'id': 'contents-title', 'type': 'heading', 'level': 1, 'text': 'کندوڠن', 'source_page': 1},
                {'id': 'entry-one', 'type': 'toc-entry', 'text': 'باب ساتو', 'source_page': 1,
                 'target_page': 2, 'page_label': 'xii', 'level': 2},
                {'id': 'entry-two', 'type': 'toc-entry', 'text': 'Appendix (2026)', 'source_page': 1,
                 'target_page': 3, 'page_label': '12', 'level': 1},
            ]},
            {'id': 'body', 'title': 'باب ساتو', 'source_page': 2, 'blocks': [
                {'id': 'body-title', 'type': 'heading', 'level': 1, 'text': 'باب ساتو', 'source_page': 2},
                {'id': 'jawi', 'type': 'paragraph', 'text': JAWI, 'source_page': 2},
                {'id': 'arabic', 'type': 'paragraph', 'text': ARABIC, 'source_page': 2},
                {'id': 'latin', 'type': 'paragraph', 'text': LATIN, 'source_page': 2},
                {'id': 'reference', 'type': 'paragraph', 'text': REFERENCE, 'source_page': 2,
                 'runs': [{'text': 'ايني چاتتن'}, {'text': '1', 'superscript': True, 'note_id': 'note-2-1'},
                          {'text': ' دالم بوکو.'}]},
                {'id': 'list', 'type': 'list-item', 'text': 'سناراي باچاءن', 'source_page': 2},
                {'id': 'art', 'type': 'image', 'text': 'ݢمبر اصل / Original illustration',
                 'source_page': 2, 'src': 'illustration.png', 'alt': 'Original geometric illustration'},
                {'id': 'note-2-1', 'type': 'footnote', 'text': NOTE, 'source_page': 2},
            ]},
            {'id': 'appendix', 'title': 'Appendix (2026)', 'source_page': 3, 'blocks': [
                {'id': 'appendix-title', 'type': 'heading', 'level': 1, 'text': 'Appendix (2026)', 'source_page': 3},
                {'id': 'index-entry', 'type': 'index-entry', 'text': 'بوکو، ١٢–١٤ / Books, 12–14',
                 'source_page': 3, 'level': 2},
            ]},
        ],
    }


def contents(path):
    with zipfile.ZipFile(path) as archive:
        documents = {name: ET.fromstring(archive.read(name)) for name in archive.namelist() if name.endswith('.xhtml')}
        return documents, ET.fromstring(archive.read('EPUB/package.opf')), archive.read('EPUB/styles.css').decode()


def text(node):
    return ''.join(node.itertext())


def assert_links_resolve(documents):
    for name, root in documents.items():
        for link in root.iter(X + 'a'):
            target = urlsplit(link.get('href'))
            assert not target.scheme and not target.netloc
            filename = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(target.path))) if target.path else name
            assert filename in documents
            if target.fragment:
                assert any(element.get('id') == unquote(target.fragment) for element in documents[filename].iter())


@pytest.mark.parametrize('language', ['ms-Arab', 'ar'])
def test_rtl_layout_preserves_mixed_text_cover_and_navigation(tmp_path, language):
    book = synthetic_book(tmp_path, language)
    path = build_epub(book, tmp_path, tmp_path / 'rtl.epub')
    assert validate_structure(path) == []
    documents, package, css = contents(path)
    assert package.get('dir') == 'rtl'
    assert package.find(O + 'spine').get('page-progression-direction') == 'rtl'
    assert [item.get('idref') for item in package.find(O + 'spine')] == ['cover-page', 'chapter-1', 'chapter-2', 'chapter-3']
    assert package.find(O + 'metadata/' + D + 'language').text == language
    assert package.find(O + 'metadata/' + D + 'creator').get('dir') == 'ltr'
    assert all(root.get('dir') == 'rtl' and root.get('lang') == language for root in documents.values())
    assert 'h1, h2, h3, h4, h5, h6 { text-align: start;' in css
    assert 'text-align: start; orphans:' in css
    assert 'ul { padding-left: 0; padding-right: 1.4em; }' in css
    assert 'padding-right: 1em; text-align: start;' in css
    body = documents['EPUB/chapter-2.xhtml']
    paragraphs = {text(node): node for node in body.iter(X + 'p')}
    for original in (JAWI, ARABIC, REFERENCE, NOTE):
        assert original in paragraphs and paragraphs[original].get('dir') == 'rtl'
    assert LATIN in paragraphs and paragraphs[LATIN].get('dir') == 'ltr'
    assert body.find('.//' + X + 'sup').text == '1'
    assert body.find('.//' + X + 'a[@' + E + 'type="noteref"]').get('href') == '#note-2-1'
    rows = documents['EPUB/chapter-1.xhtml'].findall('.//' + X + 'li[@class="toc-entry"]')
    assert rows[0].get('style') == 'margin-right: 1em'
    assert rows[0].find('.//' + X + 'span[@class="toc-page"]').get('dir') == 'ltr'
    assert rows[1].find('.//' + X + 'span[@class="toc-title"]').get('dir') == 'ltr'
    assert documents['EPUB/chapter-3.xhtml'].find('.//' + X + 'p[@class="index-entry"]').get('style') == 'margin-right: 1em'
    nav_heading = documents['EPUB/nav.xhtml'].find('.//' + X + 'h1')
    assert nav_heading.get('lang') == 'en' and nav_heading.get('dir') == 'ltr'
    assert_links_resolve(documents)
    with zipfile.ZipFile(path) as archive:
        assert archive.read('EPUB/images/cover.jpg') == (tmp_path / 'assets/cover.jpg').read_bytes()
        assert archive.read('EPUB/images/illustration.png') == (tmp_path / 'assets/illustration.png').read_bytes()
    # Format validation alone cannot prove physical placement. An independent
    # EPUB renderer must align short RTL lines right and a Latin paragraph left.
    rendered = rendered_lines(path)
    for value in ('باب ساتو', JAWI, ARABIC):
        assert rendered[value][0] > 480 * .4
        assert rendered[value][2] > 480 * .85
    latin = next(bounds for value, bounds in rendered.items() if value.startswith('A Latin paragraph'))
    assert latin[0] < 480 * .2


def rendered_lines(path):
    rendered = {}
    with pymupdf.open(path) as reader:
        reader.layout(width=480, height=640, fontsize=14)
        for page in reader:
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines', []):
                    value = ''.join(span['text'] for span in line['spans'])
                    rendered[value] = line['bbox']
    return rendered


def test_default_alignment_keeps_short_rtl_paragraphs_right_and_latin_left(tmp_path):
    # Some readers justify Arabic prose but place the final line at the left
    # margin, even when every paragraph has the correct base direction.
    book = synthetic_book(tmp_path, 'ms-Arab', cover=False)
    book['settings'] = Settings(cover_page=None).model_dump()
    assert book['settings']['alignment'] == 'justify'
    chapter = book['chapters'][1]
    texts = ['ڤراهو کچيل ميرا.', 'في عام 2025.', 'Note 2026.']
    chapter['blocks'] = [{'id': f'para-{n}', 'type': 'paragraph', 'text': value, 'source_page': 2}
                         for n, value in enumerate(texts)]
    book['chapters'] = [chapter]
    epub = build_epub(book, tmp_path, tmp_path / 'aligned.epub')
    editions = [epub]
    if tool_path('kepubify'):
        editions.append(build_kepub(epub, tmp_path / 'aligned.kepub.epub'))
    for path in editions:
        bounds = rendered_lines(path)
        for value in texts[:2]:
            assert bounds[value][2] > 480 * .8, (path.name, value, bounds[value])
        assert bounds[texts[-1]][0] < 480 * .2


@pytest.mark.parametrize('language', ['en', 'ms', 'ms-Latn', 'ar-Latn'])
def test_latin_output_keeps_existing_direction_and_styles(tmp_path, language):
    book = synthetic_book(tmp_path, language)
    book['metadata'].update(title='Stories by the sea', description='A short story.')
    book['chapters'] = [
        {'id': 'contents', 'title': 'Contents', 'source_page': 1, 'blocks': [
            {'id': 'contents-title', 'type': 'heading', 'level': 1, 'text': 'Contents', 'source_page': 1},
            {'id': 'entry', 'type': 'toc-entry', 'text': 'Chapter One', 'source_page': 1,
             'target_page': 2, 'page_label': 'xii', 'level': 2},
        ]},
        {'id': 'body', 'title': 'Chapter One', 'source_page': 2, 'blocks': [
            {'id': 'p', 'type': 'paragraph', 'text': LATIN, 'source_page': 2},
        ]},
    ]
    output = build_epub(book, tmp_path, tmp_path / 'latin.epub')
    documents, package, css = contents(output)
    assert package.get('dir') is None
    assert package.find(O + 'spine').get('page-progression-direction') is None
    assert not any(element.get('dir') for root in documents.values() for element in root.iter())
    assert package.find('.//{*}item[@media-type="font/otf"]') is None
    assert css == book_css(book['settings'])
    assert 'h1, h2, h3, h4, h5, h6 { text-align: left;' in css
    assert documents['EPUB/chapter-1.xhtml'].find('.//' + X + 'li[@class="toc-entry"]').get('style') == 'margin-left: 1em'
    assert_links_resolve(documents)


@pytest.mark.parametrize('language', ['en', 'ms', 'ms-Latn', 'ar-Latn'])
def test_rtl_passages_in_ltr_book_preserve_semantics_and_turns(tmp_path, language):
    book = synthetic_book(tmp_path, language)
    output = build_epub(book, tmp_path, tmp_path / 'mixed.epub')
    documents, package, css = contents(output)
    assert package.get('dir') is None
    assert package.find(O + 'spine').get('page-progression-direction') is None
    assert all(root.get('dir') is None and root.get('lang') == language for root in documents.values())
    assert package.find('.//' + D + 'title').get('dir') == 'rtl'
    assert package.find('.//' + D + 'description').get('dir') == 'rtl'
    assert package.find('.//' + D + 'creator').get('dir') is None
    assert package.find('.//{*}item[@media-type="font/otf"]').get('href') in css
    body = documents['EPUB/chapter-2.xhtml']
    paragraphs = {text(p): p for p in body.iter(X + 'p')}
    for original in (JAWI, ARABIC, REFERENCE, NOTE):
        assert paragraphs[original].get('dir') == 'rtl'
    assert paragraphs[LATIN].get('dir') is None
    for tag in ('h1', 'li', 'figcaption'):
        assert body.find('.//' + X + tag).get('dir') == 'rtl'
    rows = documents['EPUB/chapter-1.xhtml'].findall('.//' + X + 'li[@class="toc-entry"]')
    assert rows[0].get('dir') == 'rtl' and rows[0].get('style') == 'margin-right: 1em'
    assert rows[0].find('.//' + X + 'span[@class="toc-page"]').get('dir') == 'ltr'
    assert rows[1].get('dir') is None and rows[1].get('style') == 'margin-left: 0em'
    entry = documents['EPUB/chapter-3.xhtml'].find('.//' + X + 'p[@class="index-entry"]')
    assert entry.get('dir') == 'rtl' and entry.get('style') == 'margin-right: 1em'
    assert_links_resolve(documents)


@pytest.mark.parametrize('language,cover', [('ms-Arab', True), ('ar', False)])
def test_real_epub_and_kepub_validation_retains_rtl_unicode_and_links(tmp_path, language, cover):
    if not tool_path('kepubify') or not epubcheck_paths():
        pytest.skip('Install kepubify and EPUBCheck for full RTL format validation')
    book = synthetic_book(tmp_path, language, cover)
    epub = build_epub(book, tmp_path, tmp_path / 'book.epub')
    original = validate_epub(epub)
    report = {}
    kepub = build_kepub(epub, tmp_path / 'book.kepub.epub', report)
    for validation in (original, report):
        assert validation['engine'] == 'EPUBCheck'
        assert validation['status'] == 'passed', validation['messages']
        assert any('0 fatals / 0 errors / 0 warnings' in message for message in validation['messages'])
    before, _, _ = contents(epub)
    after, package, _ = contents(kepub)
    assert package.find(O + 'spine').get('page-progression-direction') == 'rtl'
    assert all(root.get('dir') == 'rtl' for root in after.values())
    assert_links_resolve(after)
    for name, source in before.items():
        assert after[name].get('dir') == 'rtl'
        assert ' '.join(text(source.find(X + 'body')).split()) == ' '.join(text(after[name].find(X + 'body')).split())
        assert [link.get('href') for link in source.iter(X + 'a')] == [link.get('href') for link in after[name].iter(X + 'a')]
    assert any('koboSpan' in node.get('class', '') for root in after.values() for node in root.iter())


def test_page_turn_override_preserves_arabic_language_and_embedded_font(tmp_path):
    book = synthetic_book(tmp_path, 'ar')
    book['settings']['page_direction'] = 'ltr'
    book['page_progression'] = 'rtl'
    epub = build_epub(book, tmp_path, tmp_path / 'manual.epub')
    paths = [epub]
    if tool_path('kepubify'):
        paths.append(build_kepub(epub, tmp_path / 'manual.kepub.epub'))
    for path in paths:
        documents, package, css = contents(path)
        assert package.find(O + 'spine').get('page-progression-direction') == 'ltr'
        assert documents['EPUB/chapter-2.xhtml'].get('dir') == 'rtl'
        font = package.find('.//{*}item[@media-type="font/otf"]')
        with zipfile.ZipFile(path) as archive:
            assert archive.read('EPUB/' + font.get('href')).startswith(b'OTTO')
        assert font.get('href') in css and 'SIL OPEN FONT LICENSE' in css
