"""Exercise semantic contents/index editing and real downloadable book packages."""
import io
import posixpath
import time
import zipfile
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

import pytest
import pymupdf
import pymupdf
from fastapi.testclient import TestClient

from backend import main, storage
from backend.epub import validate_structure

X = '{http://www.w3.org/1999/xhtml}'
ESCAPED_TITLE = 'Maps & <Memories> "1939"'


def wait_ready(client, book_id):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        response = client.get('/api/books/' + book_id)
        assert response.status_code == 200
        book = response.json()
        if book['status'] not in main.BUSY:
            assert not book.get('error'), book.get('error')
            return book
        time.sleep(.1)
    pytest.fail('Synthetic book did not finish within 90 seconds')


def semantic_chapters(omitted_page):
    return [
        {'id': 'contents', 'title': 'Printed contents', 'source_page': 1, 'blocks': [
            {'id': 'contents-heading', 'type': 'heading', 'level': 1, 'text': 'Printed contents', 'source_page': 1},
            {'id': 'same-chapter-link', 'type': 'toc-entry', 'text': 'Introduction', 'page_label': 'xii', 'target_page': 2, 'source_page': 1},
            {'id': 'forward-link', 'type': 'toc-entry', 'text': ESCAPED_TITLE, 'page_label': '27', 'target_page': 4, 'level': 2, 'source_page': 1,
             'runs': [{'text': 'Maps & ', 'italic': True}, {'text': '<Memories> "1939"', 'bold': True}]},
            {'id': 'omitted-link', 'type': 'toc-entry', 'text': 'Omitted appendix', 'page_label': 'A & B', 'target_page': omitted_page, 'source_page': 1},
            {'id': 'intro', 'type': 'paragraph', 'text': 'Introduction destination. This source page is in the same chapter.', 'source_page': 2},
        ]},
        {'id': 'body', 'title': ESCAPED_TITLE, 'source_page': 3, 'blocks': [
            {'id': 'body-heading', 'type': 'heading', 'level': 1, 'text': ESCAPED_TITLE, 'source_page': 3},
            {'id': 'body-start', 'type': 'paragraph', 'text': 'The chapter begins before the printed contents destination.', 'source_page': 3},
            {'id': 'forward-destination', 'type': 'paragraph', 'text': 'Forward destination on source page four.', 'source_page': 4},
            {'id': 'body-list', 'type': 'list-item', 'text': 'A list after the contents entries.', 'source_page': 4},
        ]},
        {'id': 'index', 'title': 'Index', 'source_page': 5, 'blocks': [
            {'id': 'index-heading', 'type': 'heading', 'level': 1, 'text': 'Index', 'source_page': 5},
            {'id': 'index-parent', 'type': 'index-entry', 'text': 'Railways, 20–24, 37', 'source_page': 5, 'level': 1},
            {'id': 'index-child', 'type': 'index-entry', 'text': 'East coast branch, 29, 42–44', 'source_page': 5, 'level': 3},
        ]},
    ]


@pytest.fixture
def semantic_book(tmp_path, monkeypatch):
    data = tmp_path / 'library'
    monkeypatch.setenv('IQRA_DATA_DIR', str(data))
    monkeypatch.setenv('FOLIO_DATA_DIR', str(data))
    monkeypatch.setenv('PYTHONPYCACHEPREFIX', str(tmp_path / 'pycache'))
    monkeypatch.setattr(storage, 'DATA', data)
    monkeypatch.setattr(storage, 'BOOKS', data / 'books')
    monkeypatch.setattr(main, 'BOOKS', data / 'books')
    with TestClient(main.app) as client:
        source = pymupdf.open()
        for page_number in range(1, 7):
            page = source.new_page()
            page.insert_text((55, 100), f'Semantic fixture source page {page_number}', fontsize=18)
            page.insert_text((55, 150), 'Original sample prose for contents and index navigation tests.', fontsize=12)
        source.set_metadata({'title': 'Semantic navigation fixture', 'author': 'Iqra tests'})
        response = client.post('/api/books', files={'file': ('semantic-fixture.pdf', source.tobytes(), 'application/pdf')})
        source.close()
        assert response.status_code == 202
        book = wait_ready(client, response.json()['id'])
        assert book['stats']['total_pages'] >= 6
        chapters = semantic_chapters(book['stats']['total_pages'])
        saved = client.put('/api/books/' + book['id'], json={'chapters': chapters})
        assert saved.status_code == 200, saved.text
        yield client, saved.json(), tmp_path
    for future in list(main.jobs.values()):
        future.result(timeout=120)


def export_archives(client, book, formats):
    response = client.post('/api/books/' + book['id'] + '/export', json={'format': formats})
    assert response.status_code == 202, response.text
    exported = wait_ready(client, book['id'])
    assert exported['validation']['status'] == 'passed', exported['validation']
    if storage.epubcheck_paths():
        assert exported['validation']['engine'] == 'EPUBCheck'
        zero_reports = [message for message in exported['validation']['messages'] if '0 fatals / 0 errors / 0 warnings' in message]
        assert len(zero_reports) == (2 if formats == 'both' else 1), exported['validation']['messages']
    return {name: client.get(url).content for name, url in exported['exports'].items()}


def documents(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        roots = {name: ET.fromstring(archive.read(name)) for name in archive.namelist() if name.endswith('.xhtml')}
        css = archive.read('EPUB/styles.css').decode()
    return roots, css


def text(element):
    return ''.join(element.itertext())


def assert_internal_links_resolve(roots):
    for source_name, root in roots.items():
        for link in root.iter(X + 'a'):
            target = urlsplit(link.attrib['href'])
            assert not target.scheme and not target.netloc
            target_name = posixpath.normpath(posixpath.join(posixpath.dirname(source_name), unquote(target.path))) if target.path else source_name
            assert target_name in roots
            if target.fragment:
                assert any(node.get('id') == unquote(target.fragment) for node in roots[target_name].iter())


def test_printed_contents_links_labels_escaping_and_index_survive_export(semantic_book):
    client, book, directory = semantic_book
    archives = export_archives(client, book, 'epub')
    path = directory / 'semantic.epub'
    path.write_bytes(archives['epub'])
    assert validate_structure(path) == []
    roots, css = documents(archives['epub'])
    assert_internal_links_resolve(roots)
    contents = roots['EPUB/chapter-1.xhtml']
    printed_list = contents.find('.//' + X + 'ol[@class="print-contents"]')
    assert printed_list is not None
    rows = list(printed_list)
    assert len(rows) == 3
    assert all(row.tag == X + 'li' for row in rows)
    same = rows[0].find(X + 'a')
    forward = rows[1].find(X + 'a')
    assert same.get('href') == 'chapter-1.xhtml#page-2'
    assert forward.get('href') == 'chapter-2.xhtml#page-4'
    assert text(same.find(X + 'span[@class="toc-page"]')).strip() == 'xii'
    assert text(forward.find(X + 'span[@class="toc-title"]')) == ESCAPED_TITLE
    assert forward.find('.//' + X + 'em').text == 'Maps & '
    assert forward.find('.//' + X + 'strong').text == '<Memories> "1939"'
    assert not any(node.tag.endswith('Memories') for root in roots.values() for node in root.iter())
    assert rows[2].find(X + 'a') is None
    assert text(rows[2].find('.//' + X + 'span[@class="toc-page"]')).strip() == 'A & B'
    index = roots['EPUB/chapter-3.xhtml'].findall('.//' + X + 'p[@class="index-entry"]')
    assert [text(entry) for entry in index] == ['Railways, 20–24, 37', 'East coast branch, 29, 42–44']
    assert index[0].get('style') == 'margin-left: 0em'
    assert index[1].get('style') == 'margin-left: 2em'
    assert '.index-entry' in css and 'text-indent: -1em' in css
    assert all(entry.find(X + 'a') is None for entry in index)  # Index text is not an invented destination.
    # A separate EPUB engine must keep a short entry and its folio on one line.
    # CSS table-cell spans previously pushed every folio onto a detached row.
    with pymupdf.open(path) as reader:
        reader.layout(width=480, height=640, fontsize=14)
        matching = []
        for page in reader:
            words = page.get_text('words')
            titles = [word for word in words if word[4] == 'Introduction']
            labels = [word for word in words if word[4] == 'xii']
            matching.extend((title, label) for title in titles for label in labels
                            if abs(title[3] - label[3]) < 3 and label[0] > title[2])
        assert matching, 'Printed folio detached from its contents title in an independent EPUB reader'


@pytest.mark.skipif(not storage.tool_path('kepubify'), reason='Install kepubify to verify Kobo semantic contents')
def test_kepub_preserves_contents_links_and_text(semantic_book):
    client, book, directory = semantic_book
    archives = export_archives(client, book, 'both')
    before, _ = documents(archives['epub'])
    after, _ = documents(archives['kepub'])
    assert_internal_links_resolve(after)
    transformed = False
    for name in before:
        if not name.startswith('EPUB/chapter-'):
            continue
        assert ' '.join(text(before[name].find(X + 'body')).split()) == ' '.join(text(after[name].find(X + 'body')).split())
        assert [link.get('href') for link in before[name].iter(X + 'a')] == [link.get('href') for link in after[name].iter(X + 'a')]
        transformed |= any('koboSpan' in node.get('class', '').split() for node in after[name].iter())
    assert transformed
    path = directory / 'semantic.kepub.epub'
    path.write_bytes(archives['kepub'])
    assert validate_structure(path) == []


def test_selected_range_keeps_omitted_destination_as_plain_printed_row(semantic_book):
    client, book, _ = semantic_book
    chapter = book['chapters'][0]
    settings = dict(book['settings'], start_page=1, end_page=2, cover_page=None)
    rebuilt = client.post('/api/books/' + book['id'] + '/reprocess', json={'settings': settings})
    assert rebuilt.status_code == 202, rebuilt.text
    assert wait_ready(client, book['id'])['stats']['pages'] == 2
    saved = client.put('/api/books/' + book['id'], json={'chapters': [chapter]})
    assert saved.status_code == 200, saved.text
    archives = export_archives(client, saved.json(), 'epub')
    roots, _ = documents(archives['epub'])
    assert_internal_links_resolve(roots)
    contents = roots['EPUB/chapter-1.xhtml']
    rows = contents.findall('.//' + X + 'li[@class="toc-entry"]')
    assert rows[0].find(X + 'a').get('href') == 'chapter-1.xhtml#page-2'
    assert rows[1].find(X + 'a') is None
    assert text(rows[1].find('.//' + X + 'span[@class="toc-title"]')) == ESCAPED_TITLE
    assert text(rows[1].find('.//' + X + 'span[@class="toc-page"]')).strip() == '27'
    assert all(link.get('href') != 'chapter-2.xhtml#page-4' for root in roots.values() for link in root.iter(X + 'a'))
