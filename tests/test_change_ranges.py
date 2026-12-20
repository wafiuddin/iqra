"""Group-local review positions for proposed changes to a saved book."""
from copy import deepcopy
import json
import os

import pytest

from backend import change_preview
from backend.models import Block
from test_api import client
from test_preview_changes import journal, preview, rows, stage_dirs


def test_group_indices_survive_reordering_joins_and_a_saved_insert(client):
    url, book, original = journal(client, count=6, joins=True)
    rows(book, 2)[1]['text'] = 'A manually corrected date.'
    rows(book, 3)[0]['text'] = 'A corrected sentence spanning two pages.'
    first, last = rows(book, 5)
    first['text'], last['text'] = last['text'], first['text']
    blocks = book['chapters'][0]['blocks']
    blocks.insert(blocks.index(rows(book, 6)[1]), {
        'id': 'extra', 'type': 'paragraph', 'text': 'My added paragraph.', 'source_page': 6,
    })
    saved = client.put(url, json={'chapters': book['chapters']}).raise_for_status().json()
    report = preview(client, url, saved, 1, 6).raise_for_status().json()
    assert report['unchanged'] == [1] and not report['skipped']
    groups = report['groups']
    assert [g['pages'] for g in groups] == [[2], [3, 4], [5], [6]]
    assert [g['changes'] for g in groups] == [
        {'saved': [1], 'replacement': [1]},
        {'saved': [0], 'replacement': [0]},
        {'saved': [0, 1], 'replacement': [0, 1]},
        {'saved': [1], 'replacement': []},
    ]
    for group in groups:
        assert group['saved'] == rows(saved, *group['pages'])
    assert groups[-1]['saved'][1]['text'] == 'My added paragraph.'
    directory, = stage_dirs(saved)
    staged = json.loads((directory / change_preview.MARKER).read_text())
    assert len(groups) == len(staged['groups'])
    for group, pending in zip(groups, staged['groups']):
        assert 'saved' not in pending and 'changes' not in pending
        assert pending['replacement'] == group['replacement']
    token = url + '/preview-changes/' + report['token']
    assert client.post(token, json={'selected': [2], 'changes': groups[0]['changes']}).status_code == 422
    assert client.delete(token).status_code == 204 and not stage_dirs(saved)
    assert client.get(url).json() == saved and client.get(url + '/source').content == original


def paragraph(value, **options):
    return Block(id='original', type='paragraph', source_page=2, text=value, **options).model_dump(exclude_none=True)


@pytest.mark.parametrize('before,after,saved,replacement', [
    ('ABC', 'ABC', [], []),
    ('ABCDE', 'AXCYE', [1, 3], [1, 3]),
    ('ABC', 'BAC', [0, 1], [0, 1]),
    ('ABC', 'XABC', [], [0]),
    ('ABC', 'ABXC', [], [2]),
    ('ABCX', 'ABC', [3], []),
    ('AAA', 'AA', [2], []),
    ('ABCBA', 'AXCBYA', [1, 2, 3], [1, 2, 3, 4]),
    ('ABCD', 'AXCYD', [1], [1, 3]),
    ('ABCDEF', 'AXYCZEF', [1, 3], [1, 2, 4]),
    ('AXYCZEF', 'ABCDEF', [1, 2, 4], [1, 3]),
    ('ABCD', 'XCBAD', [0, 1, 2], [0, 1, 2, 3]),
    ('ACBCD', 'ACXCYD', [2, 3], [2, 3, 4]),
    ('ABCDEF', 'ACBXDEYF', [1, 2], [1, 2, 3, 6]),
    ('AB', 'AABA', [1], [1, 2, 3]),
    ('BA', 'ABAA', [0], [0, 1, 2]),
    ('XYZ', 'AB', [0, 1, 2], [0, 1]),
    ('AB', '', [0, 1], []),
    ('', 'AB', [], [0, 1]),
    ('', '', [], []),
])
def test_changed_positions_are_sorted_and_disjoint_from_stable_edges(before, after, saved, replacement):
    old = [paragraph(c) for c in before]
    fresh = [dict(paragraph(c), id='new') for c in after]
    assert change_preview._changes(old, fresh, None, None) == {'saved': saved, 'replacement': replacement}


def test_split_around_a_bilingual_quote_keeps_marks_and_style_significant():
    quote = dict(paragraph('قَالَ «Read»', runs=[{'text': 'قَالَ '}, {'text': '«Read»', 'italic': True}]), type='quote')
    saved = [paragraph('First. Second.'), quote, paragraph('Saved ending.')]
    fresh = [paragraph('First.'), paragraph('Second.'), dict(deepcopy(quote), id='new'), paragraph('New ending.')]
    assert change_preview._changes(saved, fresh, None, None) == {'saved': [0, 2], 'replacement': [0, 1, 3]}
    for different in (dict(quote, text='قال «Read»'), dict(quote, runs=[]), dict(quote, source_page=3)):
        fresh[2] = different
        assert change_preview._changes(saved, fresh, None, None) == {
            'saved': [0, 1, 2], 'replacement': [0, 1, 2, 3]}


def test_text_styles_structure_spans_and_note_links_are_significant():
    saved = [
        paragraph('The same words'),
        paragraph('A', runs=[{'text': 'A', 'italic': True}]),
        paragraph('1', runs=[{'text': '1', 'superscript': True, 'note_id': 'note-2-1'}]),
        dict(paragraph('A'), type='footnote', id='note-2-1'),
        dict(paragraph('The same words'), type='heading', level=1),
        dict(paragraph('Contents'), type='toc-entry', target_page=12, page_label='xii'),
        paragraph('Across pages', source_end_page=3),
        paragraph('From the coast.'),
    ]
    original = deepcopy(saved)
    fresh = deepcopy(saved)
    fresh[0]['id'] = 'incidental'
    fresh[1]['runs'][0].update(italic=False, bold=True)
    fresh[2]['runs'][0]['note_id'] = 'note-2-2'
    fresh[3]['id'] = 'note-2-2'
    fresh[4]['level'] = 2
    fresh[5]['target_page'] = 13
    fresh[6]['source_end_page'] = 4
    fresh[7]['text'] += ' '
    expected = list(range(1, len(saved)))
    assert change_preview._changes(saved, fresh, None, None) == {'saved': expected, 'replacement': expected}
    assert saved == original and fresh[0]['id'] == 'incidental'


def test_identical_image_metadata_cannot_hide_changed_bytes(tmp_path):
    old, new = tmp_path / 'old', tmp_path / 'new'
    old.mkdir()
    new.mkdir()
    saved = []
    for filename in ('same.jpg', 'different.jpg'):
        before, after = old / filename, new / filename
        before.write_bytes(b'first')
        after.write_bytes(b'first' if filename == 'same.jpg' else b'other')
        os.utime(after, ns=(before.stat().st_atime_ns, before.stat().st_mtime_ns))
        saved.append(dict(paragraph('Caption'), type='image', src=filename))
    fresh = [dict(b, id='regenerated') for b in saved]
    assert change_preview._changes(saved, fresh, old, new) == {'saved': [1], 'replacement': [1]}
    fresh.insert(1, paragraph('Inserted'))
    assert change_preview._changes(saved, fresh, old, new) == {'saved': [1], 'replacement': [1, 2]}
    # Inside the changed range an exact filename and label still need matching bytes.
    fresh.insert(0, paragraph('Another insert'))
    assert change_preview._changes(saved, fresh, old, new) == {'saved': [1], 'replacement': [0, 2, 3]}
    fresh[1]['alt'] = 'New description'
    assert change_preview._changes(saved, fresh, old, new) == {'saved': [0, 1], 'replacement': [0, 1, 2, 3]}


def test_repeated_content_never_triggers_a_pairwise_search(monkeypatch):
    saved = [paragraph('Repeated')] * 10000
    fresh = [dict(saved[0], id='recreated')] * 10000
    fresh.insert(5000, paragraph('One new sentence'))
    comparisons = 0
    compare = change_preview._same

    def counted(*args):
        nonlocal comparisons
        comparisons += 1
        return compare(*args)

    monkeypatch.setattr(change_preview, '_same', counted)
    assert change_preview._changes(saved, fresh, None, None) == {'saved': [], 'replacement': [5000]}
    assert 0 < comparisons <= len(saved) + 2
    # Different ends force a scan of the entire interior. Repeated rows
    # stay visible and incur no pairwise comparisons.
    comparisons = 0
    fresh[0] = paragraph('New start')
    fresh[-1] = paragraph('New ending')
    assert change_preview._changes(saved, fresh, None, None) == {
        'saved': list(range(10000)), 'replacement': list(range(10001))}
    assert 0 < comparisons <= len(saved) + 2
