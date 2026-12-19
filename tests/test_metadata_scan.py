"""Exercise the asynchronous, local metadata scan independently of conversion."""
import json
import time

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import main, storage


@pytest.fixture
def client(tmp_path, monkeypatch):
    data = tmp_path / 'scan-library'
    monkeypatch.setenv('FOLIO_DATA_DIR', str(data))
    monkeypatch.setenv('PYTHONPYCACHEPREFIX', str(tmp_path / 'pycache'))
    monkeypatch.setattr(storage, 'DATA', data)
    monkeypatch.setattr(storage, 'BOOKS', data / 'books')
    monkeypatch.setattr(main, 'BOOKS', data / 'books')
    with TestClient(main.app) as api:
        yield api


def make_project(pages=12, title_page=12, author='Clara Rivers'):
    book = main.new_book('Archive scan.pdf', main.Settings(cover_page=None).model_dump())
    directory = storage.book_dir(book['id'])
    with pymupdf.open() as document:
        for index in range(pages):
            page = document.new_page(width=600, height=800)
            if index + 1 == title_page:
                page.insert_textbox(pymupdf.Rect(50, 140, 550, 220), 'The Hidden Orchard', fontsize=32, fontname='Times-Roman', align=1)
                if author:
                    page.insert_textbox(pymupdf.Rect(50, 280, 550, 330), 'by ' + author, fontsize=19, fontname='Times-Roman', align=1)
            else:
                page.insert_text((55, 90), 'This page contains ordinary introductory prose.', fontsize=12)
                page.insert_text((55, 115), 'By the time we reached the river, the morning was over.', fontsize=12)
                page.insert_text((55, 140), 'Preface and notes continue here.', fontsize=12)
        document.set_metadata({'title': 'Untitled', 'author': 'unknown'})
        document.save(directory / 'source.pdf')
    book.update(status='ready', stage='Ready to review', progress=100)
    book['metadata'].update(title='My saved title', author='My saved author')
    book['metadata_edited'] = True
    book['stats'].update(pages=pages, total_pages=pages, chapters=1, words=8)
    book['chapters'] = [{'id': 'edited-chapter', 'title': 'My saved chapter', 'source_page': 1,
                        'blocks': [{'id': 'edited-block', 'type': 'paragraph', 'source_page': 1,
                                    'text': 'My corrected book text must remain exactly intact.'}]}]
    book['exports'] = {'epub': '/api/books/' + book['id'] + '/download/epub'}
    storage.save_book(book)
    return book


def wait_scan(client, id_):
    states = []
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        response = client.get('/api/books/' + id_ + '/metadata-scan')
        assert response.status_code == 200, response.text
        state = response.json()
        states.append(state)
        assert 0 <= state['progress'] <= 100
        assert 0 <= state['pages_scanned'] <= state['total_pages']
        if state['status'] not in {'queued', 'processing'}:
            return state, states
        time.sleep(.05)
    pytest.fail('Metadata scan exceeded its expected duration')


def test_async_scan_reaches_page_twelve_and_preserves_saved_book(client):
    book = make_project()
    id_ = book['id']
    response = client.post('/api/books/' + id_ + '/metadata-scan')
    assert response.status_code == 202, response.text
    assert response.json()['status'] in {'queued', 'processing'}
    state, states = wait_scan(client, id_)
    assert state['status'] == 'ready', state
    assert state['pages_scanned'] == state['total_pages'] == 12
    assert state['result']['title']['value'] == 'The Hidden Orchard'
    assert state['result']['title']['page'] == 12
    assert state['result']['author']['value'] == 'Clara Rivers'
    assert state['result']['author']['page'] == 12
    assert state['result']['search']['stop_reason'] == 'found'
    assert state['result']['search']['complete'] is True
    assert [s['pages_scanned'] for s in states] == sorted(s['pages_scanned'] for s in states)
    current = client.get('/api/books/' + id_).json()
    assert current['status'] == 'ready'
    assert current['metadata'] == book['metadata']
    assert current['chapters'] == book['chapters']
    assert current['exports'] == book['exports']
    assert client.get('/api/books/' + id_ + '/metadata-scan').json()['result'] == state['result']


def test_scan_exhausts_pdf_when_author_is_not_found_instead_of_using_preface_prose(client):
    book = make_project(pages=14, title_page=9, author=None)
    id_ = book['id']
    assert client.post('/api/books/' + id_ + '/metadata-scan').status_code == 202
    state, _ = wait_scan(client, id_)
    assert state['status'] == 'ready', state
    assert state['pages_scanned'] == state['total_pages'] == 14
    assert state['result']['title']['value'] == 'The Hidden Orchard'
    assert state['result']['title']['page'] == 9
    assert state['result']['author']['value'] == ''
    assert state['result']['author']['source'] == 'none'
    assert state['result']['search']['stop_reason'] == 'end'
    assert state['result']['search']['complete'] is True


def test_scan_errors_are_visible_and_do_not_mark_the_book_as_failed(client):
    book = make_project()
    id_ = book['id']
    (storage.book_dir(id_) / 'source.pdf').write_bytes(b'An invalid source PDF')
    assert client.post('/api/books/' + id_ + '/metadata-scan').status_code == 202
    state, _ = wait_scan(client, id_)
    assert state['status'] == 'error'
    assert state['error']
    current = client.get('/api/books/' + id_).json()
    assert current['status'] == 'ready'
    assert current['metadata'] == book['metadata']
    assert current['chapters'] == book['chapters']
    assert current['exports'] == book['exports']


def test_missing_book_scan_returns_not_found(client):
    id_ = 'a' * 32
    assert client.post('/api/books/' + id_ + '/metadata-scan').status_code == 404
    assert client.get('/api/books/' + id_ + '/metadata-scan').status_code == 404


def test_active_scan_is_idempotent_allows_edits_and_blocks_conflicting_jobs(client, monkeypatch):
    book = make_project()
    id_ = book['id']
    calls = []
    monkeypatch.setattr(main.metadata_scan_pool, 'submit', lambda *args: calls.append(args))
    first = client.post('/api/books/' + id_ + '/metadata-scan')
    second = client.post('/api/books/' + id_ + '/metadata-scan')
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert len(calls) == 1
    for response in (
        client.post('/api/books/' + id_ + '/reprocess', json={'settings': book['settings']}),
        client.post('/api/books/' + id_ + '/export', json={'format': 'epub'}),
        client.post('/api/books/' + id_ + '/detect-metadata'),
        client.delete('/api/books/' + id_),
    ):
        assert response.status_code == 409, response.text
    metadata = {**book['metadata'], 'title': 'Edited during the search'}
    response = client.put('/api/books/' + id_, json={'metadata': metadata})
    assert response.status_code == 200, response.text
    assert response.json()['metadata'] == metadata
    assert client.get('/api/books/' + id_ + '/metadata-scan').json()['status'] == 'queued'


def test_processing_progress_is_persisted_and_interrupted_scans_can_restart(client, monkeypatch):
    book = make_project()
    id_ = book['id']
    directory = storage.book_dir(id_)
    main.atomic_json(directory / 'metadata-scan.json', {
        'status': 'processing', 'stage': 'Searching the PDF', 'progress': 0,
        'pages_scanned': 0, 'total_pages': 12,
    })
    main.atomic_json(directory / 'metadata-scan-progress.json', {
        'stage': 'Reading page 7 of 12', 'progress': 58, 'pages_scanned': 7, 'total_pages': 12,
    })
    state = client.get('/api/books/' + id_ + '/metadata-scan').json()
    assert state['pages_scanned'] == 7
    assert state['progress'] == 58
    assert state['stage'] == 'Reading page 7 of 12'
    main.recover_metadata_scans()
    interrupted = client.get('/api/books/' + id_ + '/metadata-scan').json()
    assert interrupted['status'] == 'error'
    assert interrupted['pages_scanned'] == 7
    assert 'try again' in interrupted['error'].lower()
    assert json.loads((directory / 'metadata-scan.json').read_text()) == interrupted
    monkeypatch.setattr(main.metadata_scan_pool, 'submit', lambda *args: None)
    restarted = client.post('/api/books/' + id_ + '/metadata-scan')
    assert restarted.status_code == 202
    assert restarted.json()['status'] == 'queued'
    assert restarted.json()['pages_scanned'] == 0
    assert not (directory / 'metadata-scan-progress.json').exists()
    assert client.get('/api/books/' + id_).json()['metadata'] == book['metadata']


def test_scan_rejects_books_while_conversion_is_running(client, monkeypatch):
    book = make_project()
    book['status'] = 'processing'
    storage.save_book(book)
    calls = []
    monkeypatch.setattr(main.metadata_scan_pool, 'submit', lambda *args: calls.append(args))
    response = client.post('/api/books/' + book['id'] + '/metadata-scan')
    assert response.status_code == 409
    assert calls == []
    assert client.get('/api/books/' + book['id'] + '/metadata-scan').json()['status'] == 'idle'


def test_scan_completion_merges_evidence_without_overwriting_edits_made_during_search(client, monkeypatch):
    book = make_project()
    id_ = book['id']
    directory = storage.book_dir(id_)
    detected = {
        'title': {'value': 'The Hidden Orchard', 'source': 'page_text', 'confidence': 'high', 'page': 12},
        'author': {'value': 'Clara Rivers', 'source': 'page_text', 'confidence': 'high', 'page': 12},
        'search': {'pages_scanned': 12, 'total_pages': 12, 'complete': True, 'stop_reason': 'found'},
    }
    metadata = {**book['metadata'], 'title': 'My newest title'}
    chapters = [{**book['chapters'][0], 'title': 'My newest chapter'}]

    def complete_subprocess(*args, **kwargs):
        assert client.get('/api/books/' + id_ + '/metadata-scan').json()['status'] == 'processing'
        response = client.put('/api/books/' + id_, json={'metadata': metadata, 'chapters': chapters})
        assert response.status_code == 200, response.text
        main.atomic_json(directory / 'metadata-scan-result.json', detected)

    monkeypatch.setattr(main.subprocess, 'run', complete_subprocess)
    main.reserve_metadata_scan(book)
    result = main.run_metadata_scan(id_)
    assert result['status'] == 'ready'
    current = client.get('/api/books/' + id_).json()
    assert current['metadata'] == metadata
    assert current['chapters'][0]['title'] == 'My newest chapter'
    assert current['chapters'][0]['blocks'][0]['text'] == book['chapters'][0]['blocks'][0]['text']
    assert current['metadata_detection'] == detected
    assert current['exports'] == {}


def test_reprocessing_clears_previous_scan_results_after_success(client):
    book = make_project(pages=2, title_page=2)
    id_ = book['id']
    directory = storage.book_dir(id_)
    main.atomic_json(directory / 'metadata-scan.json', {
        'status': 'ready', 'stage': 'Search complete', 'progress': 100,
        'pages_scanned': 1, 'total_pages': 2,
        'result': {'title': {'value': 'An old suggestion', 'source': 'pdf_metadata', 'confidence': 'high'}},
    })
    main.atomic_json(directory / 'metadata-scan-progress.json', {'pages_scanned': 1, 'total_pages': 2})
    main.atomic_json(directory / 'metadata-scan-result.json', {'title': {'value': 'An old suggestion'}})
    response = client.post('/api/books/' + id_ + '/reprocess', json={'settings': book['settings']})
    assert response.status_code == 202, response.text
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        current = client.get('/api/books/' + id_).json()
        if current['status'] not in {'queued', 'processing', 'exporting'}:
            break
        time.sleep(.05)
    assert current['status'] == 'ready', current.get('error')
    assert client.get('/api/books/' + id_ + '/metadata-scan').json()['status'] == 'idle'
    assert current['metadata']['title'] == book['metadata']['title']
    assert current['metadata_detection']['title']['value'] == 'The Hidden Orchard'
    for filename in ('metadata-scan.json', 'metadata-scan-progress.json', 'metadata-scan-result.json'):
        assert not (directory / filename).exists()
