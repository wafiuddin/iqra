from pathlib import Path

import pymupdf
import pytest

from backend.extract import extract_document
from backend.demo import create_demo_pdf


DEFAULTS = {
    'mode': 'auto', 'remove_headers': True, 'dehyphenate': True,
    'detect_chapters': True, 'include_images': True, 'ocr': 'auto',
    'ocr_language': 'eng', 'start_page': 1, 'end_page': None, 'cover_page': 1,
}


def extract(path, tmp_path, **settings):
    return extract_document(str(path), str(tmp_path / 'assets'), dict(DEFAULTS, **settings))


def all_text(result):
    return '\n'.join(block.get('text', '') for chapter in result['chapters'] for block in chapter['blocks'])


def test_sample_retains_chapters_body_and_images(tmp_path):
    source = tmp_path / 'sample.pdf'
    create_demo_pdf(source)
    result = extract(source, tmp_path)
    assert result['metadata']['title'] == 'The Moonlight Post Office'
    titles = [chapter['title'].lower() for chapter in result['chapters']]
    assert any('letter for the moon' in title for title in titles)
    assert any('cloud with cold feet' in title for title in titles)
    assert any('breakfast, eventually' in title for title in titles)
    assert 'keep a few extra biscuits' in all_text(result)
    assert (tmp_path / 'assets' / 'cover.jpg').exists()
    assert (tmp_path / 'assets' / 'source-1.jpg').exists()
    assert result['stats']['images'] >= 1


def test_text_and_repeated_headers(tmp_path):
    source = tmp_path / 'novel.pdf'
    doc = pymupdf.open()
    for i in range(4):
        page = doc.new_page()
        page.insert_text((55, 22), 'RUNNING HEADER', fontsize=8)
        page.insert_text((55, 120), 'Unique paragraph number ' + str(i) + ' belongs in the ebook.', fontsize=12)
        page.insert_text((290, 821), str(i + 1), fontsize=8)
    doc.save(source)
    doc.close()
    result = extract(source, tmp_path, mode='reflow', cover_page=None)
    text = all_text(result)
    for i in range(4):
        assert 'Unique paragraph number ' + str(i) in text
    assert 'RUNNING HEADER' not in text
    assert result['stats']['pages'] == 4


def test_selected_pages_do_not_leak_other_pages(tmp_path):
    source = tmp_path / 'range.pdf'
    doc = pymupdf.open()
    for phrase in ('FIRST_SENTINEL', 'MIDDLE_SENTINEL', 'LAST_SENTINEL'):
        page = doc.new_page()
        page.insert_text((55, 120), phrase + ' This page has enough text for reliable extraction.', fontsize=12)
    doc.save(source)
    doc.close()
    result = extract(source, tmp_path, start_page=2, end_page=2, cover_page=None, mode='reflow')
    text = all_text(result)
    assert 'MIDDLE_SENTINEL' in text
    assert 'FIRST_SENTINEL' not in text
    assert 'LAST_SENTINEL' not in text


def test_scan_ocr_extracts_real_text(tmp_path):
    if not (Path(__file__).resolve().parents[1] / '.tools/tessdata/eng.traineddata').exists():
        pytest.skip('OCR data not installed; run scripts/bootstrap_tools.py')
    original = pymupdf.open()
    page = original.new_page(width=500, height=700)
    page.insert_textbox(pymupdf.Rect(45, 100, 455, 500),
        'The morning garden was quiet.\nA small bird rested on the wooden gate.\n'
        'This scanned page contains readable sentences.\nEvery word should remain available to the reader.',
        fontsize=18, lineheight=1.6)
    raster = page.get_pixmap(dpi=180)
    scanned = pymupdf.open()
    target = scanned.new_page(width=500, height=700)
    target.insert_image(target.rect, pixmap=raster)
    source = tmp_path / 'scan.pdf'
    scanned.save(source)
    scanned.close()
    original.close()
    result = extract(source, tmp_path, mode='reflow', cover_page=None)
    assert 'morning garden was quiet' in all_text(result)
    assert result['stats']['ocr_pages'] == 1


def test_scan_without_ocr_preserves_page_instead_of_losing_it(tmp_path):
    original = pymupdf.open()
    page = original.new_page()
    page.insert_text((60, 120), 'Text within a raster image must not disappear.', fontsize=18)
    raster = page.get_pixmap()
    scanned = pymupdf.open()
    page = scanned.new_page()
    page.insert_image(page.rect, pixmap=raster)
    source = tmp_path / 'no-ocr.pdf'
    scanned.save(source)
    scanned.close()
    original.close()
    result = extract(source, tmp_path, ocr='off', cover_page=None)
    images = [block for chapter in result['chapters'] for block in chapter['blocks'] if block['type'] == 'image']
    assert images
    assert all((tmp_path / 'assets' / block['src']).is_file() for block in images)
    assert result['warnings']


def test_facsimile_retains_every_page(tmp_path):
    source = tmp_path / 'illustrated.pdf'
    doc = pymupdf.open()
    for i in range(3):
        page = doc.new_page()
        page.draw_circle((200, 300), 80 + i * 10, fill=(0.2, 0.4, 0.6))
        page.insert_text((50, 100), 'Illustration ' + str(i + 1), fontsize=20)
    doc.save(source)
    doc.close()
    result = extract(source, tmp_path, mode='facsimile', cover_page=None)
    images = [block for chapter in result['chapters'] for block in chapter['blocks'] if block['type'] == 'image']
    assert {image['source_page'] for image in images} == {1, 2, 3}
    assert result['stats']['preserved_pages'] == 3


def test_password_pdf_is_rejected_clearly(tmp_path):
    source = tmp_path / 'protected.pdf'
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 100), 'This is a protected test document.')
    doc.save(source, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='test-owner', user_pw='test-reader')
    doc.close()
    with pytest.raises(ValueError, match='(?i)(password|encrypt|protect)'):
        extract(source, tmp_path)


def test_two_column_text_reads_down_then_across(tmp_path):
    source = tmp_path / 'columns.pdf'
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    for index in range(8):
        page.insert_text((45, 100 + index * 24), 'LEFT_' + str(index) + ' This belongs to the first column.', fontsize=10)
        page.insert_text((325, 100 + index * 24), 'RIGHT_' + str(index) + ' This belongs to the next column.', fontsize=10)
    doc.save(source)
    doc.close()
    result = extract(source, tmp_path, mode='reflow', cover_page=None)
    text = all_text(result)
    assert text.index('LEFT_7') < text.index('RIGHT_0')
    for index in range(8):
        assert 'LEFT_' + str(index) in text
        assert 'RIGHT_' + str(index) in text
