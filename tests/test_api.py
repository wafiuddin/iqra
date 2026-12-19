import io
import time
import zipfile

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import main, storage


@pytest.fixture
def client(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    books = data / 'books'
    monkeypatch.setenv('FOLIO_DATA_DIR', str(data))
    monkeypatch.setenv('PYTHONPYCACHEPREFIX', str(tmp_path / 'pycache'))
    monkeypatch.setattr(storage, 'DATA', data)
    monkeypatch.setattr(storage, 'BOOKS', books)
    monkeypatch.setattr(main, 'BOOKS', books)
    with TestClient(main.app) as api:
        yield api
    for future in list(main.jobs.values()):
        future.result(timeout=120)


def wait_book(client, book_id):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        response = client.get('/api/books/' + book_id)
        assert response.status_code == 200
        book = response.json()
        if book['status'] not in main.BUSY:
            assert not book.get('error'), book.get('error')
            return book
        time.sleep(0.1)
    pytest.fail('Background job exceeded 90 seconds')


def pdf_bytes():
    doc = pymupdf.open()
    for index in range(3):
        page = doc.new_page()
        page.insert_text((50, 120), 'PAGE ' + str(index + 1) + ': This sentence must survive importing and editing.', fontsize=12)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.mark.skipif(not storage.tool_path('kepubify') or not storage.epubcheck_paths(), reason='Install local Kobo and EPUBCheck tools for this end-to-end test')
def test_demo_edit_export_download_and_invalidation(client):
    response = client.post('/api/demo')
    assert response.status_code == 202
    book = wait_book(client, response.json()['id'])
    assert book['metadata']['title'] == 'The Moonlight Post Office'
    assert set(book['exports']) == {'epub', 'kepub'}
    assert book['validation']['status'] == 'passed'
    assert len(client.get('/api/books').json()) == 1
    assert 'chapters' not in client.get('/api/books').json()[0]
    assert client.get('/api/books/' + book['id'] + '/assets/cover.jpg').headers['content-type'] == 'image/jpeg'
    metadata = dict(book['metadata'], title='My revised edition')
    block = next(b for c in book['chapters'] for b in c['blocks'] if b['type'] == 'paragraph')
    block['text'] = 'This editorial correction must appear in the downloaded book.'
    block.pop('runs', None)
    response = client.put('/api/books/' + book['id'], json={'metadata': metadata, 'chapters': book['chapters']})
    assert response.status_code == 200, response.text
    response = client.post('/api/books/' + book['id'] + '/export', json={'format': 'both'})
    assert response.status_code == 202
    exported = wait_book(client, book['id'])
    assert exported['validation']['status'] == 'passed'
    assert exported['extraction_revision'] == book['extraction_revision']
    assert exported['validation']['engine'] == 'EPUBCheck'
    assert set(exported['exports']) == {'epub', 'kepub'}
    for format_ in ('epub', 'kepub'):
        download = client.get(exported['exports'][format_])
        assert download.status_code == 200
        suffix = '.kepub.epub' if format_ == 'kepub' else '.epub'
        assert suffix in download.headers['content-disposition']
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            chapter_bytes = b''.join(archive.read(name) for name in archive.namelist() if name.endswith('.xhtml'))
            assert b'This editorial correction' in chapter_bytes
    assert client.put('/api/books/' + book['id'], json={'metadata': dict(metadata, title='A newer title')}).status_code == 200
    assert client.get(exported['exports']['epub']).status_code == 404
    assert client.delete('/api/books/' + book['id']).status_code == 204
    assert client.get('/api/books/' + book['id']).status_code == 404
    assert client.get('/api/books').json() == []


def test_upload_page_range_can_be_edited_and_reprocessed(client):
    response = client.post('/api/books', files={'file': ('range.pdf', pdf_bytes(), 'application/pdf')},
                           data={'settings': '{"start_page":2,"end_page":2,"cover_page":null}'})
    assert response.status_code == 202
    book = wait_book(client, response.json()['id'])
    assert book['stats']['pages'] == 1
    assert book['chapters'][0]['blocks'][0]['source_page'] == 2
    response = client.put('/api/books/' + book['id'], json={'chapters': book['chapters'], 'metadata': dict(book['metadata'], title='My page selection')})
    assert response.status_code == 200, response.text
    settings = dict(book['settings'], start_page=1, end_page=3)
    assert client.put('/api/books/' + book['id'], json={'settings': settings}).status_code == 409
    assert client.post('/api/books/' + book['id'] + '/reprocess', json={'settings': settings}).status_code == 202
    rebuilt = wait_book(client, book['id'])
    assert rebuilt['extraction_revision'] != book['extraction_revision']
    assert rebuilt['stats']['pages'] == 3
    assert rebuilt['metadata']['title'] == 'My page selection'


def test_invalid_input_and_cross_site_changes_are_rejected(client):
    assert client.post('/api/books', files={'file': ('file.txt', b'hello', 'text/plain')}).status_code == 400
    assert client.post('/api/books', files={'file': ('file.pdf', b'not a PDF', 'application/pdf')}).status_code == 400
    assert client.post('/api/books', files={'file': ('file.pdf', b'', 'application/pdf')}).status_code == 400
    assert client.post('/api/books', files={'file': ('file.pdf', pdf_bytes(), 'application/pdf')}, data={'settings': 'not json'}).status_code == 422
    assert client.get('/api/books').json() == []
    assert client.post('/api/demo', headers={'origin': 'https://unrelated.example'}).status_code == 403
    assert client.get('/api/health', headers={'host': 'unrelated.example'}).status_code == 400
    assert client.get('/api/books/not-a-book').status_code == 404
    assert client.get('/api/health').json()['status'] == 'ok'


def test_failed_reprocess_keeps_previous_content_and_settings(client):
    response = client.post('/api/books', files={'file': ('rollback.pdf', pdf_bytes(), 'application/pdf')})
    book = wait_book(client, response.json()['id'])
    original_chapters = book['chapters']
    invalid_settings = dict(book['settings'], start_page=20, end_page=30)
    response = client.post('/api/books/' + book['id'] + '/reprocess', json={'settings': invalid_settings})
    assert response.status_code == 202
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        current = client.get('/api/books/' + book['id']).json()
        if current['status'] not in main.BUSY:
            break
        time.sleep(0.1)
    assert current['status'] == 'ready'
    assert current['error']
    assert current['extraction_revision'] == book['extraction_revision']
    assert current['chapters'] == original_chapters
    assert current['settings'] == book['settings']


def test_second_server_cannot_interrupt_an_active_library(client):
    book = main.new_book('queued.pdf', main.Settings().model_dump())
    storage.save_book(book)
    with pytest.raises(RuntimeError, match='already running'):
        with TestClient(main.app):
            pass
    unchanged = client.get('/api/books/' + book['id']).json()
    assert unchanged['status'] == 'queued'
    assert unchanged.get('error') is None
    assert client.get('/api/health').json()['app'] == 'Iqra'


@pytest.mark.parametrize('exit_code', [0, 1])
def test_finished_worker_does_not_recreate_a_book_deleted_before_process_exit(client, monkeypatch, exit_code):
    book = main.new_book('finished.pdf', main.Settings().model_dump())
    storage.save_book(book)
    directory = storage.book_dir(book['id'])

    def exit_after_delete(command, **kwargs):
        book.update(status='ready', progress=100, stage='Ready to review')
        storage.save_book(book)
        assert client.delete('/api/books/' + book['id']).status_code == 204
        assert not directory.exists()
        return main.subprocess.CompletedProcess(command, returncode=exit_code)

    monkeypatch.setattr(main.subprocess, 'run', exit_after_delete)
    main.run_job(book['id'], 'extract')
    assert not directory.exists()
    assert client.get('/api/books/' + book['id']).status_code == 404
    assert book['id'] not in main.jobs
