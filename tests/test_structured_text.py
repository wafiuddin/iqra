from pathlib import Path
import re
import unicodedata

import pymupdf

from backend.extract import _lines, _paragraphs
from backend.structured_text import refine_structured_blocks


def refined(page, body_size=10):
    lines = _lines(page.get_text('dict', flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES))
    lines = sorted(lines, key=lambda line: (line['bbox'][1], line['bbox'][0]))
    blocks = _paragraphs(lines, 1, body_size, {'dehyphenate': True})
    result = refine_structured_blocks(blocks, lines, page.rect.width, body_size, {'dehyphenate': True})
    return lines, result


def tokens(text):
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).lower())


def test_chronology_rows_keep_complete_events_and_bold_dates():
    doc = pymupdf.open()
    page = doc.new_page(width=425, height=600)
    page.insert_text((50, 75), 'Chronology', fontsize=18)
    events = [('1915', ['Born in the coastal town.', 'The family moved the next year.']),
              ('1922', ['Starts school in the town.', 'Later attends a larger college.']),
              ('1936-39', ['Studies medicine overseas.', 'Returns after graduation.']),
              ('1945', ['Joins the medical department.', 'Later opens a private practice.'])]
    for index, (year, lines) in enumerate(events):
        y = 120 + index * 55
        page.insert_text((50, y), year, fontsize=10)
        for j, text in enumerate(lines):
            page.insert_text((102, y + j * 15), text, fontsize=10)
    original, result = refined(page)
    rows = [block for block in result if block.get('_structured')]
    assert len(rows) == 4
    for row, (date, event) in zip(rows, events):
        assert row['text'] == date + ' — ' + ' '.join(event)
        assert row['runs'][0]['bold']
        assert row['runs'][0]['text'] == date
    assert tokens(' '.join(line['text'] for line in original)) == tokens(' '.join(block['text'] for block in result))


def test_roster_pairs_stay_together_and_intro_is_separate():
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=650)
    page.insert_text((50, 100), 'The Cabinet was as follows:', fontsize=10)
    pairs = [('Adam Brown', 'Prime Minister'), ('Leena Singh', 'Commerce and Industry'),
             ('David Lee', 'Finance'), ('Amira Ibrahim', 'Education'), ('Sam Tan', 'Transport')]
    for index, (name, office) in enumerate(pairs):
        y = 130 + index * 16
        page.insert_text((50, y), name, fontsize=10)
        page.insert_text((220, y), office, fontsize=10)
    _, result = refined(page)
    assert result[0]['text'] == 'The Cabinet was as follows:'
    assert [block['text'] for block in result[1:]] == [a + ' — ' + b for a, b in pairs]
    assert all(block['runs'][0]['bold'] for block in result[1:])


def test_independent_prose_columns_are_not_rewritten_as_a_roster():
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=650)
    for index in range(5):
        y = 130 + index * 16
        page.insert_text((50, y), 'Left prose line ' + str(index), fontsize=10)
        page.insert_text((260, y), 'Right prose line ' + str(index), fontsize=10)
    _, result = refined(page)
    assert not any(block.get('_structured') for block in result)
    assert not any('—' in block['text'] for block in result)


def test_year_starting_prose_is_not_mistaken_for_date_event_rows():
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=650)
    for index, year in enumerate(['1915', '1922', '1945', '1950']):
        page.insert_text((50, 130 + index * 30), year + ' was a year of many changes in this town.', fontsize=10)
    _, result = refined(page)
    assert not any(block.get('_structured') for block in result)


def test_isolated_larger_centered_subheading_is_semantic_heading():
    doc = pymupdf.open()
    page = doc.new_page(width=425, height=600)
    page.insert_text((50, 120), 'The earlier discussion ends here.', fontsize=10)
    page.insert_textbox(pymupdf.Rect(50, 145, 375, 175), 'The Language Issue', fontsize=12, align=1)
    page.insert_text((50, 200), 'The discussion continues in ordinary paragraph text.', fontsize=10)
    _, result = refined(page)
    heading = next(block for block in result if block['text'] == 'The Language Issue')
    assert heading['type'] == 'heading'
    assert heading['level'] == 2


def test_centered_body_text_is_not_promoted_without_size_evidence():
    doc = pymupdf.open()
    page = doc.new_page(width=425, height=600)
    page.insert_text((50, 120), 'Some ordinary body text comes before.', fontsize=10)
    page.insert_textbox(pymupdf.Rect(50, 145, 375, 175), 'A centered verse line', fontsize=10, align=1)
    page.insert_text((50, 200), 'The body text continues afterward.', fontsize=10)
    _, result = refined(page)
    assert not any(block['type'] == 'heading' for block in result)


def test_date_range_month_annotation_and_continuation_stay_in_one_row():
    doc = pymupdf.open()
    page = doc.new_page(width=425, height=600)
    page.insert_text((50, 110), '1957 - 1959', fontsize=10)
    page.insert_text((50, 125), '(September) (February)', fontsize=10)
    for index, text in enumerate(['Becomes the first ambassador', 'to the overseas mission.', 'Represents the new federation.']):
        page.insert_text((180, 110 + index * 15), text, fontsize=10)
    for y, year in [(185, '1960'), (245, '1961')]:
        page.insert_text((50, y), year, fontsize=10)
        page.insert_text((180, y), 'Returns to public service.', fontsize=10)
        page.insert_text((180, y + 15), 'Accepts further responsibilities.', fontsize=10)
    _, result = refined(page)
    rows = [block for block in result if block.get('_structured')]
    assert rows[0]['text'] == '1957 - 1959 (September) (February) — Becomes the first ambassador to the overseas mission. Represents the new federation.'
    assert sum('(September)' in block['text'] for block in result) == 1


def test_two_row_chronology_continuation_with_strong_alignment():
    doc = pymupdf.open()
    page = doc.new_page(width=425, height=600)
    for index, year in enumerate(['1972', '1973']):
        y = 110 + index * 100
        page.insert_text((50, y), year, fontsize=10)
        for line in range(4):
            page.insert_text((110, y + line * 15), 'Event detail on line ' + str(line) + '.', fontsize=10)
    _, result = refined(page)
    assert len([block for block in result if block.get('_structured')]) == 2
