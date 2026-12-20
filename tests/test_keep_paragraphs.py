"""Opt in to retain a saved correction without replacing an entire page by hand."""
from copy import deepcopy
from io import BytesIO
import json
from random import Random
from string import ascii_lowercase
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from backend import change_preview, paragraph_keep, storage
from test_api import client, wait_book
from test_preview_changes import downloads, journal, preview, rows, stage_dirs


def corrected_journal(client):
    url, book, source = journal(client, count=4)
    first, second = rows(book, 2)
    first['text'] = first['text'].replace('boats', 'boat')
    first['runs'] = [
        {'text': 'Entry 2 describes the ', 'italic': True},
        {'text': 'boat', 'bold': True},
        {'text': ' anchored along the shore.'},
    ]
    second['text'] = second['text'].replace('lamp', 'lump')
    saved = client.put(url, json={'chapters': book['chapters']}).raise_for_status().json()
    return url, saved, source


def test_keep_one_correction_in_both_exports_and_undo_every_file(client):
    url, book, source = corrected_journal(client)
    fmt = 'both' if storage.tool_path('kepubify') else 'epub'
    client.post(url + '/export', json={'format': fmt}).raise_for_status()
    book = wait_book(client, book['id'])
    old_files = downloads(client, book)
    candidate = preview(client, url, book, 1, 3).raise_for_status().json()
    group, = candidate['groups']
    assert candidate['unchanged'] == [1, 3]
    assert group['pages'] == [2] and group['keepable'] == [0, 1]
    assert group['saved'] == rows(book, 2)
    assert 'boats' in group['replacement'][0]['text'] and 'lamp' in group['replacement'][1]['text']
    directory, = stage_dirs(book)
    pending, = json.loads((directory / change_preview.MARKER).read_text())['groups']
    assert 'saved' not in pending and 'keepable' not in pending
    token = url + '/preview-changes/' + candidate['token']
    request = {'selected': [2], 'keep': [{'page': 2, 'indices': [0]}]}
    updated = client.post(token, json=request).raise_for_status().json()
    assert rows(updated, 2) == [rows(book, 2)[0], group['replacement'][1]]
    assert rows(updated, 1, 3, 4) == rows(book, 1, 3, 4)
    assert not stage_dirs(updated) and client.post(token, json=request).status_code == 409
    assert updated['warnings'] == book['warnings']
    files = downloads(client, updated)
    assert set(files) == ({'epub', 'kepub'} if fmt == 'both' else {'epub'})
    assert updated['validation']['status'] == 'passed'
    if storage.epubcheck_paths():
        assert updated['validation']['engine'] == 'EPUBCheck'
        assert sum('0 fatals / 0 errors / 0 warnings' in m for m in updated['validation']['messages']) == len(files)
    for data in files.values():
        with ZipFile(BytesIO(data)) as archive:
            root = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
        lines = [''.join(p.itertext()) for p in root.findall('.//{*}p')]
        assert rows(book, 2)[0]['text'] in lines and group['replacement'][1]['text'] in lines
        assert rows(book, 2)[1]['text'] not in lines and group['replacement'][0]['text'] not in lines
        assert any(''.join(em.itertext()).strip() == 'Entry 2 describes the' for em in root.findall('.//{*}em'))
        assert any(''.join(b.itertext()) == 'boat' for b in root.findall('.//{*}strong'))
    restored = client.post(url + '/undo-rebuild').raise_for_status().json()
    assert restored['chapters'] == book['chapters'] and downloads(client, restored) == old_files
    assert client.get(url + '/source').content == source


def test_invalid_stale_and_forged_choices_leave_the_book_intact(client):
    url, book, source = corrected_journal(client)
    path = url + '/preview-changes/'
    keep = {'page': 2, 'indices': [0]}

    def token():
        return path + preview(client, url, book, 2, 2).raise_for_status().json()['token']

    first = token()
    assert client.post(first, json={'selected': [2], 'keep': [dict(keep, text='Injected')]}).status_code == 422
    assert client.post(first, json={'selected': [2], 'keep': [dict(keep, indices=[0, 1])]}).status_code == 409
    assert client.get(url).json() == book and not stage_dirs(book)
    forged = token()
    marker = stage_dirs(book)[0] / change_preview.MARKER
    proposal = json.loads(marker.read_text())
    group = proposal['groups'][0]
    group['keepable'] = [0, 1]
    group['replacement'].reverse()
    marker.write_text(json.dumps(proposal))
    assert client.post(forged, json={'selected': [2], 'keep': [keep]}).status_code == 409
    assert client.get(url).json() == book and not stage_dirs(book)
    stale = token()
    new = client.put(url, json={'metadata': dict(book['metadata'], title='Another title')}).raise_for_status().json()
    assert client.post(stale, json={'selected': [2], 'keep': [keep]}).status_code == 409
    assert client.get(url).json() == new and not stage_dirs(book)
    assert client.get(url + '/source').content == source


def example():
    lines = ['At dawn we reached the harbor with a blue sail.',
             'Mira wrote her final message on the faded paper.',
             'My grandfather enjoyed fresh mangoes and tea.']
    blocks = [dict(id=str(i), source_page=2, text=s, type='paragraph') for i, s in enumerate(lines)]
    book = dict(source_spans=True, chapters=[dict(blocks=blocks)], stats={'ocr_pages': 0}, warnings=[])
    group = dict(chapter=0, pages=[2], reconstructed=False, uncertain_pages=[], warnings=[],
                 replacement=[dict(b, id='new-' + b['id']) for b in blocks])
    group['replacement'][0]['text'] = lines[0].replace('harbor', 'harbour')
    group['replacement'][1]['runs'] = [{'text': lines[1], 'italic': True}]
    return book, group, blocks


def test_style_only_change_and_unrelated_ocr_page_are_safe_to_keep():
    book, group, saved = example()
    book['stats']['ocr_pages'] = 1
    book['warnings'] = [{'code': 'ocr_review', 'pages': [1]}, {'code': 'quality_checked', 'pages': []}]
    assert paragraph_keep.eligible(book, group, saved) == [0, 1]
    replacement = deepcopy(group['replacement'])
    paragraph_keep.retain(book, [group], [paragraph_keep.Keep(page=2, indices=[1])])
    assert group['replacement'] == [replacement[0], saved[1], replacement[2]]
    assert group['replacement'][1] is not saved[1]


@pytest.mark.parametrize('case', [
    'legacy', 'reconstructed', 'uncertain', 'multiple', 'different-count', 'one-change',
    'warning-old', 'warning-new', 'unlocated-ocr', 'missing-ocr', 'long', 'short', 'many',
    'duplicate', 'near-duplicate', 'reordered', 'different-words', 'position', 'continued',
    'footnote', 'heading', 'quote', 'image', 'list-item', 'target', 'linked-note', 'bad-runs',
])
def test_ambiguous_or_linked_groups_only_allow_whole_replacement(case):
    book, group, saved = example()
    fresh = group['replacement']
    if case == 'legacy':
        del book['source_spans']
    elif case == 'reconstructed':
        group['reconstructed'] = True
    elif case == 'uncertain':
        group['uncertain_pages'] = [2]
    elif case == 'multiple':
        group['pages'].append(3)
    elif case == 'different-count':
        fresh.pop()
    elif case == 'one-change':
        fresh[1].pop('runs')
    elif case == 'warning-old':
        book['warnings'] = [{'code': 'ocr_review', 'pages': [2]}]
        book['stats']['ocr_pages'] = 1
    elif case == 'warning-new':
        group['warnings'] = [{'code': 'complex_reflow', 'pages': [2]}]
    elif case == 'unlocated-ocr':
        book['warnings'] = [{'code': 'ocr_review', 'pages': []}]
    elif case == 'missing-ocr':
        book['stats']['ocr_pages'] = 1
    elif case in ('long', 'short'):
        fresh[2]['text'] = saved[2]['text'] = 'Too short' if case == 'short' else 'A coastal town. ' * 80
    elif case == 'many':
        saved.extend(saved * 12)
        fresh.extend(fresh * 12)
    elif case in ('duplicate', 'near-duplicate'):
        fresh[2]['text'] = saved[2]['text'] = saved[0]['text'] + ('' if case == 'duplicate' else ' Today.')
    elif case == 'reordered':
        fresh.reverse()
    elif case == 'different-words':
        fresh[0]['text'] = 'Another unrelated entry has taken its place.'
    elif case == 'position':
        fresh[1]['source_page'] = 3
    elif case == 'continued':
        saved[1]['source_end_page'] = 3
    elif case == 'target':
        saved[2]['target_page'] = 6
    elif case == 'linked-note':
        fresh[1]['runs'][0]['note_id'] = 'note-2-1'
    elif case == 'bad-runs':
        fresh[1]['runs'][0]['text'] = 'Different content'
    else:
        saved[2]['type'] = fresh[2]['type'] = case
    assert paragraph_keep.eligible(book, group, saved) == []
    with pytest.raises(ValueError):
        paragraph_keep.retain(book, [group], [paragraph_keep.Keep(page=2, indices=[0])])


@pytest.mark.parametrize('keep', [
    [{'page': 2, 'indices': [0, 0]}],
    [{'page': 2, 'indices': [0]}, {'page': 2, 'indices': [1]}],
    [{'page': 3, 'indices': [0]}],
    [{'page': 2, 'indices': [2]}],
    [{'page': 2, 'indices': [-1]}],
    [{'page': 2, 'indices': [33]}],
    [{'page': 2, 'indices': [0, 1]}],
])
def test_only_distinct_changed_positions_on_the_selected_page_can_be_kept(keep):
    book, group, _ = example()
    original = deepcopy(group)
    choices = change_preview.Choices(selected=[2], keep=keep)
    with pytest.raises(ValueError):
        paragraph_keep.retain(book, [group], choices.keep)
    assert group == original


@pytest.mark.parametrize('invalid', [
    {'page': True, 'indices': [1]}, {'page': 2, 'indices': ['1']}, {'page': 2, 'indices': [False]},
    {'page': 2, 'indices': []}, {'page': 2, 'indices': list(range(33))},
    {'page': 2, 'indices': [1], 'text': 'client text'},
])
def test_keep_input_is_bounded_and_strict(invalid):
    with pytest.raises(ValidationError):
        change_preview.Choices(selected=[2], keep=[invalid])


def test_edit_distance_budget_includes_insertions_and_has_an_absolute_limit():
    line = 'abcdefghijklmnopqrst'
    assert paragraph_keep._close(line, line[:-2] + 'UV')
    assert not paragraph_keep._close(line, line[:-3] + 'UVW')
    assert paragraph_keep._close(line, 'x' + line[:-1])
    assert paragraph_keep._close(line * 45, line * 45 + '12345678')
    assert not paragraph_keep._close(line * 45, line * 45 + '123456789')


def test_two_competing_matches_can_share_less_than_seventy_percent_of_their_trigrams():
    book, group, saved = example()
    left = 'abcdefghijklmnopqrst'
    right = 'abcxefghijklynopqrst'
    assert paragraph_keep._close(left, right)
    assert len(paragraph_keep._trigrams(left) & paragraph_keep._trigrams(right)) == 12
    for index, text in enumerate((left, right)):
        saved[index]['text'] = text
        group['replacement'][index].update(text=text, runs=[dict(text=text, bold=True)])
    assert paragraph_keep.eligible(book, group, saved) == []


def test_shared_openings_stop_at_the_cross_comparison_budget(monkeypatch):
    book, group, saved = example()
    random = Random(28)
    saved[:] = [dict(id=str(i), type='paragraph', source_page=2,
                     text='a' * 111 + ''.join(random.choices(ascii_lowercase, k=889))) for i in range(32)]
    group['replacement'] = [dict(b, runs=[dict(text=b['text'], bold=True)]) for b in saved]
    compared = 0
    close = paragraph_keep._close

    def count(left, right):
        nonlocal compared
        if left != right:
            compared += max(len(left), len(right))
        return close(left, right)

    monkeypatch.setattr(paragraph_keep, '_close', count)
    assert paragraph_keep.eligible(book, group, saved) == []
    assert compared == 64000
