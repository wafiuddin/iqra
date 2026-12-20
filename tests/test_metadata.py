from pathlib import Path

import pymupdf
import pytest

from backend.extract import extract_document
from backend.metadata import detect_pdf_metadata
from backend.models import Settings


def write_pdf(path, lines, metadata=None, scan=False, body=True):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    for text, size, y in lines:
        page.insert_textbox(pymupdf.Rect(45, y, 555, y + size * 2), text, fontsize=size,
                            fontname="Times-Roman", align=1)
    if body:
        page = doc.new_page(width=600, height=800)
        page.insert_textbox(pymupdf.Rect(60, 90, 540, 650),
                            "This opening paragraph belongs to the story, and must stay in the book. " * 18,
                            fontsize=12, fontname="Times-Roman")
    if metadata:
        doc.set_metadata(metadata)
    if scan:
        scanned = pymupdf.open()
        for source in doc:
            target = scanned.new_page(width=source.rect.width, height=source.rect.height)
            target.insert_image(target.rect, pixmap=source.get_pixmap(dpi=180))
        scanned.save(path)
        scanned.close()
    else:
        doc.save(path)
    doc.close()
    return path


def test_printed_title_and_explicit_byline_without_pdf_metadata(tmp_path):
    source = write_pdf(tmp_path / 'download.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 17, 300)])
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'The Moonlit Garden'
    assert found['title']['source'] == 'page_text'
    assert found['title']['page'] == 1
    assert found['author']['value'] == 'Jane Rivers'
    assert found['author']['confidence'] == 'high'


def test_bare_author_line_is_an_explicitly_low_confidence_guess(tmp_path):
    source = write_pdf(tmp_path / 'download.pdf', [('The Moonlit Garden', 32, 160), ('Jane Rivers', 17, 300)])
    found = detect_pdf_metadata(str(source))
    assert found['author']['value'] == 'Jane Rivers'
    assert found['author']['confidence'] == 'low'
    assert found['author']['page'] == 1


def test_multiline_title_and_separate_by_label(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('Journeys Beyond', 30, 130), ('the Northern Sea', 30, 165), ('By', 15, 285), ('Amelia Hart', 16, 310)])
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'Journeys Beyond the Northern Sea'
    assert found['author']['value'] == 'Amelia Hart'


def test_good_embedded_metadata_wins_and_has_provenance(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Cover Subtitle', 32, 160), ('by An Other', 17, 300)],
                       {'title': 'A Verified Title', 'author': 'The Research Collective'})
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'A Verified Title'
    assert found['author']['value'] == 'The Research Collective'
    assert found['title']['source'] == found['author']['source'] == 'pdf_metadata'


@pytest.mark.parametrize('title,author', [('Untitled', 'Microsoft Office User'), ('Microsoft Word - draft.docx', 'admin'), ('scan0001.pdf', 'unknown')])
def test_generic_and_tool_generated_metadata_does_not_hide_printed_identity(tmp_path, title, author):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 17, 300)],
                       {'title': title, 'author': author})
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'The Moonlit Garden'
    assert found['author']['value'] == 'Jane Rivers'
    assert found['title']['source'] == 'page_text'


def test_publisher_and_place_are_not_authors(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 140), ('Evergreen Press', 17, 275), ('New York', 17, 320), ('A Novel', 17, 360), ('Copyright 2020', 10, 600)])
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'The Moonlit Garden'
    assert found['author'] == {'value': '', 'source': 'none', 'confidence': 'low'}


def test_body_prose_without_a_title_does_not_become_bibliographic_metadata(tmp_path):
    source = write_pdf(tmp_path / 'source.pdf', [('The morning garden was quiet.', 18, 140), ('A small bird rested on the gate.', 18, 200)])
    found = detect_pdf_metadata(str(source), source_name='An Original Filename.pdf')
    assert found['title']['value'] == 'An Original Filename'
    assert found['title']['source'] == 'filename'
    assert found['author']['source'] == 'none'


def test_scan_cover_uses_real_local_ocr(tmp_path):
    if not (Path(__file__).resolve().parents[1] / '.tools/tessdata/eng.traineddata').is_file():
        pytest.skip('Local OCR language data is not installed')
    source = write_pdf(tmp_path / 'scan.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 20, 300)], scan=True)
    found = detect_pdf_metadata(str(source), Settings().model_dump())
    assert found['title']['value'] == 'The Moonlit Garden'
    assert found['author']['value'] == 'Jane Rivers'
    assert found['title']['source'] == found['author']['source'] == 'ocr'
    assert found['author']['confidence'] == 'medium'


def test_scan_ocr_off_falls_back_without_inventing_identity(tmp_path):
    source = write_pdf(tmp_path / 'scan.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 20, 300)], scan=True)
    found = detect_pdf_metadata(str(source), {'ocr': 'off'}, source_name='My scanned book.pdf')
    assert found['title']['value'] == 'My scanned book'
    assert found['title']['source'] == 'filename'
    assert found['author']['value'] == ''


def test_extraction_applies_detection_and_retains_other_metadata(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 17, 300)], {'subject': 'A test description'})
    settings = Settings().model_dump()
    result = extract_document(str(source), str(tmp_path / 'assets'), settings, source_name='download.pdf')
    assert result['metadata']['title'] == 'The Moonlit Garden'
    assert result['metadata']['author'] == 'Jane Rivers'
    assert result['metadata']['description'] == 'A test description'
    assert result['metadata_detection']['title']['source'] == 'page_text'
    text = ' '.join(block['text'] for chapter in result['chapters'] for block in chapter['blocks'])
    assert 'opening paragraph belongs to the story' in text


def test_missing_author_is_found_when_metadata_has_title_only(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160), ('Jane Rivers', 17, 300)], {'title': 'The Moonlit Garden'})
    found = detect_pdf_metadata(str(source))
    assert found['title']['source'] == 'pdf_metadata'
    assert found['author']['value'] == 'Jane Rivers'


def test_later_large_heading_does_not_displace_the_cover_title(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 24, 160), ('by Jane Rivers', 15, 300)])
    with pymupdf.open(source) as document:
        later = document.new_page(width=600, height=800)
        later.insert_textbox(pymupdf.Rect(40, 80, 560, 300), 'A New Beginning', fontsize=50, align=1)
        document.save(tmp_path / 'later.pdf')
    found = detect_pdf_metadata(str(tmp_path / 'later.pdf'))
    assert found['title']['value'] == 'The Moonlit Garden'
    assert found['title']['page'] == 1


def test_by_at_the_start_of_prose_is_not_an_author(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 140), ('By the time we reached the river', 12, 300), ('the evening sky had already darkened.', 12, 320)])
    found = detect_pdf_metadata(str(source))
    assert found['author']['value'] == ''


def test_deliberately_lowercase_author_initials_are_supported(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('Collected Poems', 32, 140), ('by e. e. cummings', 17, 300)])
    found = detect_pdf_metadata(str(source))
    assert found['author']['value'] == 'e. e. cummings'


def test_metadata_newlines_separate_words_instead_of_joining_them(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [], {'title': 'Moby\nDick', 'author': 'Herman\tMelville'})
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'Moby Dick'
    assert found['author']['value'] == 'Herman Melville'


def test_smaller_connecting_title_line_is_retained(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('THE ART OF', 16, 100), ('SLOW DAYS', 38, 145), ('by Jane Rivers', 17, 300)])
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'THE ART OF SLOW DAYS'


def test_progressive_search_finds_identity_on_page_twelve(tmp_path):
    source = tmp_path / 'late-title.pdf'
    doc = pymupdf.open()
    for index in range(12):
        page = doc.new_page(width=600, height=800)
        if index == 11:
            page.insert_textbox(pymupdf.Rect(40, 100, 560, 180), 'Beyond the Orchard', fontsize=32, align=1)
            page.insert_textbox(pymupdf.Rect(40, 230, 560, 290), 'by Amelia Hart', fontsize=18, align=1)
        else:
            page.insert_text((60, 100), 'By the time we returned, the garden had grown quiet.', fontsize=12)
            page.insert_text((60, 125), 'This is introductory prose without a contributor credit.', fontsize=12)
    doc.set_metadata({'title': 'someTitle', 'author': 'someAuthor'})
    doc.save(source)
    doc.close()
    progress = tmp_path / 'progress.json'
    found = detect_pdf_metadata(str(source), progress_path=str(progress))
    assert found['title']['value'] == 'Beyond the Orchard'
    assert found['author']['value'] == 'Amelia Hart'
    assert found['title']['page'] == found['author']['page'] == 12
    assert found['search'] == {'pages_scanned': 12, 'total_pages': 12, 'complete': True, 'stop_reason': 'found'}
    import json
    state = json.loads(progress.read_text())
    assert state['pages_scanned'] == 12
    assert state['progress'] == 100


def test_search_reaches_the_end_when_author_is_not_found(tmp_path):
    source = tmp_path / 'no-author.pdf'
    doc = pymupdf.open()
    for index in range(14):
        page = doc.new_page()
        if index == 0:
            page.insert_text((80, 140), 'A Quiet Valley', fontsize=30)
        page.insert_text((60, 300), 'By the time we returned, the day was nearly over.', fontsize=12)
    doc.save(source)
    doc.close()
    found = detect_pdf_metadata(str(source))
    assert found['author']['value'] == ''
    assert found['search']['pages_scanned'] == found['search']['total_pages'] == 14
    assert found['search']['stop_reason'] == 'end'
    assert found['search']['complete'] is True


def test_budget_limit_is_reported_instead_of_claiming_a_complete_search(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 17, 300)])
    found = detect_pdf_metadata(str(source), time_budget=0)
    assert found['search']['stop_reason'] == 'budget'
    assert found['search']['complete'] is False
    assert found['search']['pages_scanned'] == 0
    assert found['search']['message']


def test_vector_title_page_with_readable_footer_uses_ocr_and_labels_editors(tmp_path):
    if not (Path(__file__).resolve().parents[1] / '.tools/tessdata/eng.traineddata').is_file():
        pytest.skip('Local OCR language data is not installed')
    doc = pymupdf.open()
    first = doc.new_page(width=600, height=800)
    first.insert_textbox(pymupdf.Rect(50, 100, 550, 200), 'Advance Reading Copy', fontsize=32, align=1)
    doc.new_page().insert_text((50, 120), 'Publisher information appears on this page.', fontsize=12)
    original = pymupdf.open()
    page = original.new_page(width=600, height=800)
    for text, size, y in [('Navigating the North', 35, 100), ('A Journey through Memory', 18, 180),
                          ('Edited by', 14, 270), ('Amelia Hart', 18, 310), ('and Noah Stone', 18, 340)]:
        page.insert_textbox(pymupdf.Rect(40, y, 560, y + 70), text, fontsize=size, align=1)
    svg = page.get_svg_image(text_as_path=True)
    with pymupdf.open(stream=svg.encode(), filetype='svg') as vector:
        with pymupdf.open(stream=vector.convert_to_pdf(), filetype='pdf') as converted:
            doc.insert_pdf(converted)
    original.close()
    doc[2].insert_text((10, 780), 'Navigating the North: A Journey through Memory. Example Press, 2024.', fontsize=7)
    doc.set_metadata({'title': 'someTitle', 'author': 'someAuthor'})
    source = tmp_path / 'outlined.pdf'
    doc.save(source)
    assert not doc[2].get_image_info()
    assert 'Navigating the North' not in doc[2].get_text('text', clip=pymupdf.Rect(20, 20, 580, 700))
    doc.close()
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'Navigating the North: A Journey through Memory'
    assert found['author']['value'] == 'Amelia Hart and Noah Stone'
    assert found['author']['role'] == 'editor'
    assert found['title']['source'] == 'ocr'
    assert found['title']['page'] == 3
    assert found['search']['pages_scanned'] == 3


def test_search_stops_at_a_credible_identity_before_the_end(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 17, 300)])
    found = detect_pdf_metadata(str(source))
    assert found['search']['stop_reason'] == 'found'
    assert found['search']['pages_scanned'] == 1
    assert found['search']['total_pages'] == 2


def test_import_progress_can_stay_inside_its_metadata_stage(tmp_path):
    import json
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160), ('by Jane Rivers', 17, 300)])
    progress = tmp_path / 'progress.json'
    detect_pdf_metadata(str(source), progress_path=str(progress), progress_range=(3, 5))
    assert json.loads(progress.read_text())['progress'] == 5


def test_native_corroboration_repairs_only_spacing_without_changing_letters():
    from backend.metadata import _corroborate_spacing
    native = [{'text': 'Collected Memories: The Life of Jane Rivers, Example Press, 2020.'}]
    assert _corroborate_spacing('Collected Memories: The Life of JaneRivers', native) == 'Collected Memories: The Life of Jane Rivers'
    assert _corroborate_spacing('Collected Memories: The Life of JoanRivers', native) == 'Collected Memories: The Life of JoanRivers'


def test_native_corroboration_maps_expanding_casefold_characters():
    from backend.metadata import _corroborate_spacing
    native = [{'text': 'Die lange Straße am See, Example Press, 2020.'}]
    assert _corroborate_spacing('Die lange STRASSEamSee', native) == 'Die lange Straße am See'


def test_printed_title_can_complete_a_trusted_embedded_author(tmp_path):
    source = write_pdf(tmp_path / 'file.pdf', [('The Moonlit Garden', 32, 160)], {'author': 'Jane Rivers', 'title': 'someTitle'})
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'The Moonlit Garden'
    assert found['author']['source'] == 'pdf_metadata'
    assert found['search']['pages_scanned'] == 1
    assert found['search']['stop_reason'] == 'found'


def test_empty_opening_pages_do_not_end_the_search(tmp_path):
    source = tmp_path / 'blank-opening.pdf'
    document = pymupdf.open()
    for _ in range(11):
        document.new_page(width=600, height=800)
    page = document.new_page(width=600, height=800)
    page.insert_textbox(pymupdf.Rect(40, 100, 560, 180), 'Beyond the Orchard', fontsize=32, align=1)
    page.insert_textbox(pymupdf.Rect(40, 230, 560, 290), 'by Amelia Hart', fontsize=18, align=1)
    document.save(source)
    document.close()
    found = detect_pdf_metadata(str(source))
    assert found['title']['value'] == 'Beyond the Orchard'
    assert found['author']['value'] == 'Amelia Hart'
    assert found['search']['pages_scanned'] == 12


def test_ocr_does_not_upgrade_an_uncertain_bare_name(tmp_path):
    if not (Path(__file__).resolve().parents[1] / '.tools/tessdata/eng.traineddata').is_file():
        pytest.skip('Local OCR language data is not installed')
    source = write_pdf(tmp_path / 'scan.pdf', [('The Moonlit Garden', 32, 160), ('Jane Rivers', 18, 300)], scan=True)
    found = detect_pdf_metadata(str(source))
    assert found['author']['value'] == 'Jane Rivers'
    assert found['author']['source'] == 'ocr'
    assert found['author']['confidence'] == 'low'


@pytest.mark.parametrize("title,filename,expected", [
    ("River Notes - Winter Light - Ebooks.Example", "River Notes (ebooks.example).pdf", "River Notes - Winter Light"),
    ("River Notes - ebooks.example", "river.pdf", "River Notes - ebooks.example"),
    ("River Notes - weather.example", "River Notes - weather.example.pdf", "River Notes - weather.example"),
    ("A Guide to ebooks.example", "A Guide to ebooks.example.pdf", "A Guide to ebooks.example"),
    ("Winter Light — pdfs.example", "Winter Light otherpdfs.example.pdf", "Winter Light — pdfs.example"),
])
def test_only_remove_separate_file_service_tag_repeated_in_the_filename(tmp_path, title, filename, expected):
    path = tmp_path / "test.pdf"
    write_pdf(path, [], metadata={"title": title, "author": "Ria Amran"})
    result = detect_pdf_metadata(str(path), source_name=filename)
    assert result["title"]["value"] == expected
    assert result["author"]["value"] == "Ria Amran"
