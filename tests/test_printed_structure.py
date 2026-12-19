"""Synthetic printed layouts: boundaries come from source text and geometry."""
from copy import deepcopy
import re

from backend.extract import _paragraphs
from backend.structured_text import _baseline_rows, refine_structured_blocks


def line(text, y, x=50, size=10.5, italic=False, bold=False, runs=None):
    return {'text': text, 'runs': runs or [{'text': text, 'bold': bold, 'italic': italic}],
            'bbox': (x, y, x + min(340, len(text) * size * .43), y + size),
            'size': size, 'block': 0, 'line': 0, 'dir': (1, 0)}


def refine(lines, body_size=11.5):
    ordered = [item for row in _baseline_rows(lines) for item in row]
    blocks = _paragraphs(ordered, 1, body_size, {'dehyphenate': True})
    original = deepcopy(blocks)
    result = refine_structured_blocks(blocks, ordered, 450, body_size, {'dehyphenate': True})
    assert blocks == original, 'Refinement must not mutate the caller\'s blocks'
    # Reflow may replace a line break with a space, but never creates or loses text.
    expected = re.sub(r'\s+', '', ''.join(item['text'] for item in ordered))
    actual = re.sub(r'\s+', '', ''.join(item['text'] for item in result))
    assert actual == expected
    assert all(''.join(run['text'] for run in block['runs']) == block['text'] for block in result)
    return result


def test_inline_chronology_keeps_printed_dashes_and_complete_date_labels():
    labels = ['1901', '1907–09', '1912 (April) – 1914 (June)']
    source = []
    for index, label in enumerate(labels):
        y = 80 + index * 60
        source.extend([line(label + ' — An original event begins here', y),
                       line('and continues on the next printed line.', y + 14, x=68)])
    result = refine(source)
    rows = [block for block in result if block.get('_chronology_row')]
    assert len(rows) == 3
    for row, label in zip(rows, labels):
        assert row['text'] == label + ' — An original event begins here and continues on the next printed line.'
        assert row['runs'][0] == {'text': label, 'bold': True, 'italic': False}
        assert row['_structured']
        assert row['_continuation_left'] == 68
        assert row['text'].count('—') == 1


def test_year_starting_continuation_is_not_a_new_chronology_row():
    source = [line('1900 was the birth year already mentioned on the previous page.', 70, x=68)]
    for index, year in enumerate(['1910', '1920', '1930']):
        y = 110 + index * 50
        source.extend([line(year + ' — This later event starts here', y), line('and ends here.', y + 14, x=68)])
    result = refine(source)
    assert not result[0].get('_structured')
    assert result[0]['text'].startswith('1900 was')
    assert len([block for block in result if block.get('_chronology_row')]) == 3


def test_year_prose_and_single_date_are_not_inferred_to_be_a_chronology():
    result = refine([line('1901 was an eventful year in this account.', 80),
                     line('1902 brought another event described in prose.', 115),
                     line('1903 — A single printed date does not prove a list.', 150)])
    assert not any(block.get('_chronology_row') for block in result)


def test_isolated_italic_diary_dates_and_subheads_are_level_two_headings():
    source = [line('The previous entry ends here.', 70, size=11.5),
              line('May 7 [1987] — Visit to the harbour', 110, size=12, italic=True),
              line('The recorded visit begins in normal prose.', 132, size=11.5),
              line('The Northern Harbour', 175, size=12, italic=True),
              line('The next account keeps its original wording.', 197, size=11.5)]
    result = refine(source)
    headings = [block for block in result if block['type'] == 'heading']
    assert [block['text'] for block in headings] == ['May 7 [1987] — Visit to the harbour', 'The Northern Harbour']
    assert all(block['level'] == 2 and all(run['italic'] for run in block['runs']) for block in headings)


def test_adjacent_date_lines_keep_their_shared_entry_without_fabricating_a_range():
    result = refine([line('Thursday, May 7, 1987', 70, size=12, italic=True),
                     line('Friday, May 8 1987', 85, size=12, italic=True),
                     line('Both days were spent beside the river.', 107, size=11.5)])
    assert result[0]['type'] == 'heading'
    assert result[0]['text'] == 'Thursday, May 7, 1987 Friday, May 8 1987'
    assert '—' not in result[0]['text']
    assert result[1]['type'] == 'paragraph'


def test_explicit_numbered_report_keeps_its_number_and_inline_bold_prose_stays_prose():
    source = [line('Report No. 12 — Harbour inspection', 70, size=12, italic=True),
              line('Transport. The original paragraph starts with an emphasized label.', 92, size=11.5,
                   runs=[{'text': 'Transport.', 'bold': True, 'italic': False},
                         {'text': ' The original paragraph starts with an emphasized label.', 'bold': False, 'italic': False}]),
              line('12', 145), line('A standalone number does not become a report title.', 166)]
    result = refine(source)
    assert [block['text'] for block in result if block['type'] == 'heading'] == ['Report No. 12 — Harbour inspection']
    prose = next(block for block in result if block['text'].startswith('Transport.'))
    assert prose['type'] == 'paragraph' and prose['runs'][0]['bold']


def test_italic_sentence_and_small_note_are_not_promoted_to_headings():
    result = refine([line('Earlier prose ends here.', 70, size=11.5),
                     line('This sentence is emphasized, not a title.', 110, size=12, italic=True),
                     line('Normal prose continues.', 132, size=11.5),
                     line('A small note label', 175, size=9, italic=True),
                     line('The note retains ordinary note text.', 187, size=9)])
    assert not any(block['type'] == 'heading' for block in result)


def test_hanging_references_keep_individual_entries_and_original_emphasis():
    source = [line('Bibliography', 30, size=18), line('Selected References', 70, italic=True)]
    entries = [('Aster, Jo 1981: Original journeys.', 'Harbour City: Lantern Press.'),
               ('Collected papers — Unpublished notebooks.', '(Archive folder B).'),
               ('Bell, Ari 1993: The northern route.', 'River City: Map House.'),
               ('Chen, Lin 2004: Working letters.', 'Hill City: Paper Press.')]
    for index, (first, second) in enumerate(entries):
        y = 84 + index * 28
        source.extend([line(first, y), line(second, y + 14, x=68)])
    result = refine(source)
    assert next(block for block in result if block['text'] == 'Selected References')['type'] == 'heading'
    rows = [block for block in result if block.get('_reference_row')]
    assert [block['text'] for block in rows] == [first + ' ' + second for first, second in entries]
    assert all(block['type'] == 'paragraph' and block['_structured'] for block in rows)


def test_split_numbered_reference_labels_do_not_reorder_or_duplicate_the_text():
    source = []
    for index, label in enumerate(['1.', '2a.', '3.']):
        y = 80 + index * 42
        # Superscripts may give the value a slightly higher top than its label.
        source.extend([line(label, y), line('Original meeting record from 1980.', y - .3, x=80),
                       line('Further source details retained here.', y + 14, x=80)])
    rows = [block for block in refine(source) if block.get('_reference_row')]
    assert [block['text'] for block in rows] == [label + ' Original meeting record from 1980. Further source details retained here.'
                                               for label in ['1.', '2a.', '3.']]


def test_isolated_year_mentions_in_normal_indented_prose_are_not_references():
    source = []
    for index in range(4):
        y = 70 + index * 70
        source.extend([line('The discussion continues in ordinary prose.', y),
                       line('The events of 1980 are considered here.', y + 14),
                       line('A new paragraph begins at the normal first-line indent.', y + 28, x=68),
                       line('Its remaining lines return to the ordinary left margin.', y + 42)])
    assert not any(block.get('_reference_row') for block in refine(source))
