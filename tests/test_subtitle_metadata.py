"""Original title-page fixtures for tightly set subtitles and contributor roles."""
import pymupdf
import pytest

from backend.metadata import detect_pdf_metadata


TITLE = 'BEYOND THE NORTHERN HORIZON'
SUBTITLE = "As Told in a Sailor's Letters Home from the Open Sea"


def title_book(tmp_path, credit=('by Mira Tan',), subtitle_y=(195, 216), subtitle_left=None):
    path = tmp_path / 'title-page.pdf'
    with pymupdf.open() as document:
        first = document.new_page(width=600, height=800)
        first.insert_text((110, 100), TITLE, fontsize=20)
        document.new_page(width=600, height=800).insert_text(
            (50, 100), 'Publication information appears on this introductory page.', fontsize=12)
        page = document.new_page(width=600, height=800)

        def line(text, size, baseline, left=None):
            width = pymupdf.get_text_length(text, fontsize=size, fontname='helv')
            page.insert_text(((600 - width) / 2 if left is None else left, baseline), text,
                             fontsize=size, fontname='helv')

        for text, baseline in zip(('BEYOND THE', 'NORTHERN', 'HORIZON'), (90, 130, 170)):
            line(text, 36, baseline)
        for text, baseline in zip(("As Told in a Sailor's Letters", 'Home from the Open Sea'), subtitle_y):
            line(text, 18, baseline, subtitle_left)
        for index, text in enumerate(credit):
            line(text, 16, 310 + index * 24)
        document.set_metadata({'title': 'someTitle', 'author': 'someAuthor'})
        document.save(path)
    return path


def test_overlapping_font_boxes_do_not_drop_either_subtitle_line(tmp_path):
    source = title_book(tmp_path)
    with pymupdf.open(source) as document:
        page = document[2]
        title = page.search_for('HORIZON')[0]
        first = page.search_for("As Told in a Sailor's Letters")[0]
        second = page.search_for('Home from the Open Sea')[0]
        # The glyphs are readable, but adjacent ascent/descent boxes overlap.
        assert title.y0 < first.y0 < title.y1
        assert first.y0 < second.y0 < first.y1
    found = detect_pdf_metadata(str(source), {'ocr': 'off'})
    assert found['title']['value'] == TITLE + ': ' + SUBTITLE
    assert found['title']['evidence'] == TITLE + ': ' + SUBTITLE
    assert found['title']['source'] == 'page_text'
    assert found['title']['page'] == 3
    assert found['author']['value'] == 'Mira Tan'
    assert found['author']['confidence'] == 'high'
    assert 'role' not in found['author']


@pytest.mark.parametrize('credit, expected', [
    (('Compiled by Mira Tan',), 'Mira Tan'),
    (('Compiler: Mira Tan',), 'Mira Tan'),
    (('Compiled by', 'Mira Tan', 'and Noah Stone'), 'Mira Tan and Noah Stone'),
])
def test_explicit_compiler_credit_keeps_its_role_and_complete_subtitle(tmp_path, credit, expected):
    found = detect_pdf_metadata(str(title_book(tmp_path, credit=credit)), {'ocr': 'off'})
    assert found['title']['value'] == TITLE + ': ' + SUBTITLE
    assert found['author']['value'] == expected
    assert found['author']['role'] == 'compiler'
    assert found['author']['confidence'] == 'high'
    assert found['author']['page'] == 3
    assert found['search']['pages_scanned'] == 3


def test_editor_credit_stays_distinct_from_author_and_compiler(tmp_path):
    source = title_book(tmp_path, credit=('Edited by', 'Mira Tan', 'and Noah Stone'))
    found = detect_pdf_metadata(str(source), {'ocr': 'off'})
    assert found['title']['value'] == TITLE + ': ' + SUBTITLE
    assert found['author']['value'] == 'Mira Tan and Noah Stone'
    assert found['author']['role'] == 'editor'
    assert found['author']['confidence'] == 'high'


@pytest.mark.parametrize('positions,left', [((177, 216), None), ((195, 216), 20)])
def test_overprinted_or_side_text_is_not_attached_as_a_subtitle(tmp_path, positions, left):
    source = title_book(tmp_path, subtitle_y=positions, subtitle_left=left)
    found = detect_pdf_metadata(str(source), {'ocr': 'off'})
    assert found['title']['value'] == TITLE
    assert found['author']['value'] == 'Mira Tan'


def test_explicit_authorship_is_preferred_to_a_separate_compiler_credit(tmp_path):
    source = title_book(tmp_path, credit=('Compiled by Noah Stone', 'by Mira Tan'))
    found = detect_pdf_metadata(str(source), {'ocr': 'off'})
    assert found['title']['value'] == TITLE + ': ' + SUBTITLE
    assert found['author']['value'] == 'Mira Tan'
    assert 'role' not in found['author']
