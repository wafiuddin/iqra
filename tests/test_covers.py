"""Cover discovery tests keep network responses deterministic, but use real files,
background reprocessing, image decoding and ebook packaging.
"""
import io
import json
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend import covers, main, storage
from backend.demo import create_demo_pdf


def test_catalog_normalizes_records_and_rejects_unsafe_or_duplicate_links(monkeypatch):
    records = {'docs': [
        {'key': 'OL42W', 'cover_i': 42, 'title': 'A useful book', 'author_name': ['A Writer', None], 'first_publish_year': 2000},
        {'key': '/works/OL43W', 'cover_i': 42, 'title': 'Duplicate cover'},
        {'key': 'https://unrelated.example/works/OL1W', 'cover_i': 99, 'title': 'Unsafe link'},
        {'key': '/works/OL1W', 'cover_i': True, 'title': 'Invalid ID'},
        {'key': '/works/OL1W', 'cover_i': 10, 'title': ''},
        None,
    ]}
    monkeypatch.setattr(covers, 'request_bytes', lambda *a, **k: (json.dumps(records).encode(), 'application/json'))
    assert covers.search_covers('A useful book') == [{'cover_id': 42, 'title': 'A useful book', 'author': 'A Writer',
                                                    'year': 2000, 'source_url': 'https://openlibrary.org/works/OL42W'}]


def test_provider_transport_rejects_foreign_redirects_and_oversized_responses(monkeypatch):
    original_client = httpx.Client
    calls = []

    def redirect(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={'location': 'http://127.0.0.1/private'})

    monkeypatch.setattr(covers.httpx, 'Client', lambda **kwargs: original_client(transport=httpx.MockTransport(redirect), **kwargs))
    with pytest.raises(covers.CoverError, match='unsupported address'):
        covers.request_bytes('https://covers.openlibrary.org/b/id/42-L.jpg')
    assert len(calls) == 1
    with pytest.raises(covers.CoverError, match='Unsupported cover provider'):
        covers.request_bytes('https://unrelated.example/image.jpg')
    assert len(calls) == 1
    monkeypatch.setattr(covers.httpx, 'Client', lambda **kwargs: original_client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b'123456789')), **kwargs))
    with pytest.raises(covers.CoverError, match='too large'):
        covers.request_bytes('https://covers.openlibrary.org/b/id/42-L.jpg', limit=5)


def test_missing_thumbnail_and_unreadable_catalog_are_reported(monkeypatch):
    image = Image.new('RGB', (1, 1), 'white')
    output = io.BytesIO()
    image.save(output, 'PNG')
    monkeypatch.setattr(covers, 'request_bytes', lambda *a, **k: (output.getvalue(), 'image/png'))
    with pytest.raises(covers.CoverError, match='too small'):
        covers.fetch_cover(42)
    monkeypatch.setattr(covers, 'request_bytes', lambda *a, **k: (b'<html>Error</html>', 'text/html'))
    with pytest.raises(covers.CoverError, match='unreadable search'):
        covers.search_covers('Some title')


@pytest.fixture
def client(tmp_path, monkeypatch):
    data = tmp_path / 'library'
    monkeypatch.setenv('FOLIO_DATA_DIR', str(data))
    monkeypatch.setenv('PYTHONPYCACHEPREFIX', str(tmp_path / 'pycache'))
    monkeypatch.setattr(storage, 'DATA', data)
    monkeypatch.setattr(storage, 'BOOKS', data / 'books')
    monkeypatch.setattr(main, 'BOOKS', data / 'books')
    with TestClient(main.app) as api:
        yield api
    for future in list(main.jobs.values()):
        future.result(timeout=120)


def ready(client, id_):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        response = client.get('/api/books/' + id_)
        assert response.status_code == 200
        book = response.json()
        if book['status'] not in main.BUSY:
            assert not book.get('error'), book.get('error')
            return book
        time.sleep(.1)
    pytest.fail('Background conversion did not finish')


def import_book(client, tmp_path, no_pdf_cover=False):
    path = tmp_path / 'original.pdf'
    create_demo_pdf(path)
    response = client.post('/api/books', files={'file': ('original.pdf', path.read_bytes(), 'application/pdf')},
                           data={'settings': json.dumps({'cover_page': None} if no_pdf_cover else {})})
    assert response.status_code == 202, response.text
    return ready(client, response.json()['id'])


def image_bytes():
    image = Image.new('RGB', (320, 480), '#235543')
    # A two-tone fixture also detects incorrectly returning a previous PDF cover.
    image.paste('#eadcc4', (25, 70, 295, 180))
    output = io.BytesIO()
    image.save(output, format='PNG')
    return output.getvalue()


@pytest.fixture
def catalog(monkeypatch):
    requests = []
    response = {'docs': [
        {'key': '/works/OL11W', 'cover_i': 120123, 'title': "Alice's Adventures in Wonderland",
         'author_name': ['Lewis Carroll'], 'first_publish_year': 1865},
        {'key': '/works/OL12W', 'cover_i': 120124, 'title': 'Alice in Wonderland',
         'author_name': ['Lewis Carroll'], 'first_publish_year': 1900},
    ]}

    def request(url, params=None, limit=8 * 1024 * 1024):
        requests.append((url, params))
        if urlsplit(url).hostname == 'openlibrary.org':
            return json.dumps(response).encode(), 'application/json'
        assert urlsplit(url).hostname == 'covers.openlibrary.org'
        return image_bytes(), 'image/png'

    monkeypatch.setattr(covers, 'request_bytes', request)
    return requests, response


def search(client, id_, title="Alice's Adventures in Wonderland", author='Lewis Carroll'):
    result = client.post('/api/books/' + id_ + '/cover-search', json={'title': title, 'author': author})
    assert result.status_code == 200, result.text
    return result.json()


def test_search_sends_only_catalog_fields_and_reuses_book_cache(client, tmp_path, catalog):
    requests, _ = catalog
    book = import_book(client, tmp_path)
    assert requests == []  # Import and local detection never query the catalog.
    found = search(client, book['id'])
    assert found['provider'] == 'Open Library'
    assert len(found['candidates']) == 2
    candidate = found['candidates'][0]
    assert candidate['cover_id'] == 120123
    assert candidate['source_url'] == 'https://openlibrary.org/works/OL11W'
    assert candidate['thumbnail_url'].startswith('/api/books/' + book['id'] + '/cover-candidates/')
    assert candidate['author'] == 'Lewis Carroll'
    assert len(requests) == 1
    url, params = requests[0]
    assert urlsplit(url).hostname == 'openlibrary.org'
    assert params['title'] == "Alice's Adventures in Wonderland"
    assert params['author'] == 'Lewis Carroll'
    assert not {'file', 'pdf', 'text', 'pages', 'source'} & set(params)
    assert search(client, book['id'])['candidates'] == found['candidates']
    assert len(requests) == 1
    preview = client.get(candidate['thumbnail_url'])
    assert preview.status_code == 200
    assert preview.headers['content-type'] == 'image/jpeg'
    with Image.open(io.BytesIO(preview.content)) as image:
        assert image.format == 'JPEG'
        assert image.mode == 'RGB'
        assert image.width > 0 and image.height > image.width
    before = len(requests)
    assert client.get(candidate['thumbnail_url']).status_code == 200
    assert len(requests) == before
    unchanged = client.get('/api/books/' + book['id']).json()
    assert unchanged['metadata'] == book['metadata']
    assert unchanged['chapters'] == book['chapters']


def test_selected_cover_preserves_edits_survives_reprocess_and_is_embedded(client, tmp_path, catalog):
    book = import_book(client, tmp_path, no_pdf_cover=True)
    id_ = book['id']
    metadata = dict(book['metadata'], title='My carefully named edition', author='Edited author')
    block = next(b for c in book['chapters'] for b in c['blocks'] if b['type'] == 'paragraph')
    block['text'] = 'A saved editorial correction must survive selecting a cover.'
    block.pop('runs', None)
    saved = client.put('/api/books/' + id_, json={'metadata': metadata, 'chapters': book['chapters']})
    assert saved.status_code == 200
    search(client, id_)
    selected = client.post('/api/books/' + id_ + '/cover', json={'cover_id': 120123})
    assert selected.status_code == 200, selected.text
    chosen = selected.json()
    assert chosen['cover']['source'] == 'openlibrary'
    assert chosen['cover']['cover_id'] == 120123
    assert chosen['metadata'] == metadata
    assert chosen['chapters'] == book['chapters']
    assert chosen['exports'] == {}
    assert chosen['validation']['status'] == 'not_run'
    actual_cover = client.get('/api/books/' + id_ + '/assets/cover.jpg').content
    assert actual_cover.startswith(b'\xff\xd8')
    formats = 'both' if storage.tool_path('kepubify') else 'epub'
    assert client.post('/api/books/' + id_ + '/export', json={'format': formats}).status_code == 202
    exported = ready(client, id_)
    for url in exported['exports'].values():
        download = client.get(url)
        assert download.status_code == 200
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            assert archive.read('EPUB/images/cover.jpg') == actual_cover
            assert b'cover-image' in archive.read('EPUB/package.opf')
    assert client.post('/api/books/' + id_ + '/reprocess', json={'settings': chosen['settings']}).status_code == 202
    rebuilt = ready(client, id_)
    assert rebuilt['metadata'] == metadata
    assert rebuilt['cover']['source'] == 'openlibrary'
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content == actual_cover
    assert rebuilt['exports'].get('epub')
    for url in rebuilt['exports'].values():
        with zipfile.ZipFile(io.BytesIO(client.get(url).content)) as archive:
            assert archive.read('EPUB/images/cover.jpg') == actual_cover
    restored = client.post('/api/books/' + id_ + '/cover/reset')
    assert restored.status_code == 200, restored.text
    assert restored.json()['cover']['source'] == 'none'
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').status_code == 404


def test_restore_pdf_cover_and_replacing_selection_invalidates_downloads(client, tmp_path, catalog):
    book = import_book(client, tmp_path)
    id_ = book['id']
    original = client.get('/api/books/' + id_ + '/assets/cover.jpg').content
    search(client, id_)
    assert client.post('/api/books/' + id_ + '/cover', json={'cover_id': 120123}).status_code == 200
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content != original
    assert client.post('/api/books/' + id_ + '/export', json={'format': 'epub'}).status_code == 202
    exported = ready(client, id_)
    restored = client.post('/api/books/' + id_ + '/cover/reset')
    assert restored.status_code == 200
    assert restored.json()['cover']['source'] == 'pdf'
    assert restored.json()['exports'] == {}
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content == original
    assert client.get(exported['exports']['epub']).status_code == 404


def test_empty_catalog_and_failed_search_do_not_change_book(client, tmp_path, catalog, monkeypatch):
    _, response = catalog
    book = import_book(client, tmp_path)
    original = client.get('/api/books/' + book['id'] + '/assets/cover.jpg').content
    response['docs'] = []
    assert search(client, book['id'])['candidates'] == []

    def unavailable(*args, **kwargs):
        raise covers.CoverError('Open Library is temporarily unavailable. Try again later.', status_code=503)

    monkeypatch.setattr(covers, 'request_bytes', unavailable)
    failed = client.post('/api/books/' + book['id'] + '/cover-search', json={'title': 'Another title', 'author': ''})
    assert failed.status_code == 503
    assert 'unavailable' in failed.json()['detail']
    assert client.get('/api/books/' + book['id'] + '/assets/cover.jpg').content == original
    assert client.get('/api/books/' + book['id']).json()['metadata'] == book['metadata']


def test_unlisted_ids_and_corrupt_remote_images_cannot_replace_a_cover(client, tmp_path, catalog, monkeypatch):
    book = import_book(client, tmp_path)
    id_ = book['id']
    original = client.get('/api/books/' + id_ + '/assets/cover.jpg').content
    search(client, id_)
    assert client.post('/api/books/' + id_ + '/cover', json={'cover_id': 999999}).status_code in {400, 404}
    assert client.get('/api/books/' + id_ + '/cover-candidates/999999').status_code in {400, 404}
    assert client.post('/api/books/' + id_ + '/cover', json={'cover_id': -1}).status_code == 422
    assert client.post('/api/books/' + id_ + '/cover', json={'cover_id': 120123, 'url': 'http://localhost/secret'}).status_code == 422
    monkeypatch.setattr(covers, 'request_bytes', lambda *args, **kwargs: (b'<html>Not an image</html>', 'text/html'))
    failed = client.post('/api/books/' + id_ + '/cover', json={'cover_id': 120123})
    assert failed.status_code in {400, 422, 502}
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content == original
    assert client.get('/api/books/' + id_).json()['cover']['source'] == 'pdf'


def test_detection_endpoint_is_read_only_for_existing_metadata(client, tmp_path):
    book = import_book(client, tmp_path)
    id_ = book['id']
    edited = dict(book['metadata'], title='An intentional custom title', author='An intentional custom author')
    assert client.put('/api/books/' + id_, json={'metadata': edited}).status_code == 200
    detected = client.post('/api/books/' + id_ + '/detect-metadata')
    assert detected.status_code == 200, detected.text
    suggestions = detected.json()
    assert suggestions['title']['value'] == 'The Moonlight Post Office'
    assert suggestions['author']['value'] == 'Iqra Studio'
    assert suggestions['title']['source'] == 'pdf_metadata'
    assert client.get('/api/books/' + id_).json()['metadata'] == edited


def test_openlibrary_retries_empty_search_with_main_title_but_not_errors(monkeypatch):
    attempts = []
    candidate = {'cover_id': 22, 'title': 'A Night Library', 'author': 'Mira Tan', 'year': 2020,
                 'source_url': 'https://openlibrary.org/works/OL22W'}

    def search_catalog(title, author):
        attempts.append((title, author))
        return [candidate] if title == 'A Night Library' and not author else []

    monkeypatch.setattr(covers, 'search_covers', search_catalog)
    response = covers.search_cover_suggestions('A Night Library: Collected Stories', 'Mira Tan and Daniel Lee')
    assert [c['candidate_id'] for c in response['candidates']] == ['openlibrary:22']
    assert attempts == [('A Night Library: Collected Stories', 'Mira Tan and Daniel Lee'), ('A Night Library', '')]
    assert response['provider'] == 'Open Library'
    assert 'main title' in response['message']

    def unavailable(title, author):
        attempts.append((title, author))
        raise covers.CoverError('Open Library is unavailable.', 503)

    attempts.clear()
    monkeypatch.setattr(covers, 'search_covers', unavailable)
    with pytest.raises(covers.CoverError, match='unavailable'):
        covers.search_cover_suggestions('A Night Library: Collected Stories', 'Mira Tan')
    assert len(attempts) == 1


def test_removed_google_endpoints_and_candidates_are_rejected_before_network(monkeypatch):
    def unexpected_network(**kwargs):
        pytest.fail('Removed providers must never make a network request')

    monkeypatch.setattr(covers.httpx, 'Client', unexpected_network)
    for url in ['https://www.googleapis.com/books/v1/volumes', 'https://books.google.com/books/content',
                'https://books.googleusercontent.com/books/content']:
        with pytest.raises(covers.CoverError, match='Unsupported cover provider'):
            covers.request_bytes(url)
    with pytest.raises(covers.CoverError, match='no longer available'):
        covers.fetch_candidate({'source': 'google', 'volume_id': 'Legacy42'})


def test_upload_cover_rejects_bad_files_preserves_book_and_exports_locally(client, tmp_path):
    book = import_book(client, tmp_path, no_pdf_cover=True)
    id_ = book['id']
    for content, media_type in [(b'not an image', 'image/png'), (b'<svg></svg>', 'image/svg+xml')]:
        response = client.post('/api/books/' + id_ + '/cover/upload', files={'file': ('cover.png', content, media_type)})
        assert response.status_code in {400, 502}
        assert client.get('/api/books/' + id_).json()['cover']['source'] == 'none'
    too_large = client.post('/api/books/' + id_ + '/cover/upload', files={'file': ('cover.png', b'x' * (8 * 1024 * 1024 + 1), 'image/png')})
    assert too_large.status_code == 413
    selected = client.post('/api/books/' + id_ + '/cover/upload', files={'file': ('../my-cover.png', image_bytes(), 'image/png')})
    assert selected.status_code == 200, selected.text
    uploaded = selected.json()
    assert uploaded['cover'] == {'source': 'upload', 'filename': 'my-cover.png'}
    assert uploaded['metadata'] == book['metadata']
    assert uploaded['chapters'] == book['chapters']
    pixels = client.get('/api/books/' + id_ + '/assets/cover.jpg').content
    assert pixels.startswith(b'\xff\xd8')
    assert client.post('/api/books/' + id_ + '/reprocess', json={'settings': uploaded['settings']}).status_code == 202
    rebuilt = ready(client, id_)
    assert rebuilt['cover']['source'] == 'upload'
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content == pixels
    assert client.post('/api/books/' + id_ + '/export', json={'format': 'epub'}).status_code == 202
    exported = ready(client, id_)
    with zipfile.ZipFile(io.BytesIO(client.get(exported['exports']['epub']).content)) as archive:
        assert archive.read('EPUB/images/cover.jpg') == pixels
        assert b'cover-image' in archive.read('EPUB/package.opf')
    reset = client.post('/api/books/' + id_ + '/cover/reset')
    assert reset.status_code == 200
    assert reset.json()['cover']['source'] == 'none'


def test_obsolete_search_cache_cannot_return_or_download_google_candidates(client, tmp_path, catalog):
    requests, _ = catalog
    book = import_book(client, tmp_path)
    id_ = book['id']
    original = client.get('/api/books/' + id_ + '/assets/cover.jpg').content
    directory = storage.book_dir(id_)
    stale = {'candidate_id': 'google:Legacy42', 'source': 'google', 'volume_id': 'Legacy42',
             'title': 'Old catalog entry', 'author': '', 'year': None,
             'source_url': 'https://books.google.com/books?id=Legacy42'}
    storage.atomic_json(directory / 'cover-search.json', {'version': 2, 'timestamp': time.time(),
                        'query': {'title': "Alice's Adventures in Wonderland", 'author': 'Lewis Carroll'},
                        'response': {'provider': 'Open Library + Google Books', 'candidates': [stale]}, 'candidates': [stale]})
    (directory / '.cover-cache').mkdir(exist_ok=True)
    (directory / '.cover-cache' / 'google-Legacy42-M.jpg').write_bytes(image_bytes())
    assert client.get('/api/books/' + id_ + '/cover-candidates/google%3ALegacy42').status_code == 404
    assert client.post('/api/books/' + id_ + '/cover', json={'candidate_id': 'google:Legacy42'}).status_code == 422
    assert requests == []
    found = search(client, id_)
    assert found['provider'] == 'Open Library'
    assert all(candidate['source'] == 'openlibrary' for candidate in found['candidates'])
    assert len(requests) == 1
    assert json.loads((directory / 'cover-search.json').read_text())['version'] == 3
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content == original


def test_saved_legacy_cover_survives_offline_reprocess_and_export(client, tmp_path, monkeypatch):
    # Simulate a previously downloaded cover in this isolated synthetic project.
    book = import_book(client, tmp_path, no_pdf_cover=True)
    id_ = book['id']
    uploaded = client.post('/api/books/' + id_ + '/cover/upload', files={'file': ('saved.png', image_bytes(), 'image/png')})
    assert uploaded.status_code == 200
    legacy = uploaded.json()
    legacy['cover'] = {'source': 'google', 'candidate_id': 'google:Legacy42'}
    storage.save_book(legacy)
    pixels = client.get('/api/books/' + id_ + '/assets/cover.jpg').content

    def no_network(*args, **kwargs):
        pytest.fail('Saved cover reuse must not request a removed provider')

    monkeypatch.setattr(covers, 'request_bytes', no_network)
    assert client.post('/api/books/' + id_ + '/reprocess', json={'settings': legacy['settings']}).status_code == 202
    rebuilt = ready(client, id_)
    assert rebuilt['cover'] == legacy['cover']
    assert client.get('/api/books/' + id_ + '/assets/cover.jpg').content == pixels
    assert rebuilt['exports'].get('epub')
    for url in rebuilt['exports'].values():
        with zipfile.ZipFile(io.BytesIO(client.get(url).content)) as archive:
            assert archive.read('EPUB/images/cover.jpg') == pixels
    reset = client.post('/api/books/' + id_ + '/cover/reset')
    assert reset.status_code == 200
    assert reset.json()['cover']['source'] == 'none'
