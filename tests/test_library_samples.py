"""Exercise the sample picker without writing to the reader's library."""
import pytest
from fastapi.testclient import TestClient

from backend import main, storage
from backend.demo import SAMPLES
from backend.extract import extract_document


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'BOOKS', tmp_path / 'books')
    monkeypatch.setattr(main, 'BOOKS', storage.BOOKS)

    # Run extraction synchronously below. test_api exercises the export worker.
    def capture(book, *actions):
        assert actions == ('extract', 'auto-export')
        storage.save_book(book)
        return book

    monkeypatch.setattr(main, 'enqueue', capture)
    with TestClient(main.app) as client:
        yield client


@pytest.mark.parametrize('sample,title', [
    ('moon', 'The Moonlight Post Office'),
    ('tide', 'The Pocket Ocean'),
    ('garden', 'The Midnight Garden'),
    ('cloud', 'A Map of the Clouds'),
])
def test_sample_has_matching_cover_and_complete_editable_story(shelf, sample, title):
    response = shelf.post('/api/demo', params={'sample': sample})
    assert response.status_code == 202
    queued = response.json()
    assert queued['filename'] == title + '.pdf'
    assert queued['sample'] == sample
    assert shelf.get('/api/books').json()[0]['sample'] == sample
    assert shelf.get('/api/books/' + queued['id']).json()['sample'] == sample
    directory = storage.book_dir(queued['id'])
    book = extract_document(str(directory / 'source.pdf'), str(directory / 'assets'), queued['settings'])
    story = SAMPLES[sample]
    assert book['metadata']['title'] == title
    assert book['metadata']['author'] == 'Iqra Studio'
    assert book['metadata']['description'] == story.description
    assert book['stats']['ocr_pages'] == 0
    assert book['stats']['pages'] == (5 if sample == 'moon' else 4)
    cover, *chapters = book['chapters']
    assert cover['blocks'][0]['type'] == 'image'
    assert (directory / 'assets' / 'cover.jpg').is_file()
    assert [chapter['title'] for chapter in chapters] == [heading for heading, _ in story.chapters]
    for chapter, (_, paragraphs) in zip(chapters, story.chapters):
        prose = ' '.join(block['text'] for block in chapter['blocks'] if block['type'] == 'paragraph')
        assert ' '.join(paragraphs) in ' '.join(prose.split())


def test_unknown_sample_does_not_create_a_project(shelf):
    assert shelf.post('/api/demo', params={'sample': '../other'}).status_code == 422
    assert not list(storage.BOOKS.iterdir())
