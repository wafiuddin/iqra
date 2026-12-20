"""Printed Malay and Indonesian title pages, including misleading front matter."""
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend import epub, fidelity, metadata, storage
from backend.demo_rtl import _map_glyphs
from backend.extract import extract_document
from backend.models import Settings
from test_native_rtl import typeset


TITLES = {'ms': 'Kisah Laut Biru', 'id': 'Langit di Atas Kota'}
NAMES = {'ms': 'Aisyah binti Musa', 'id': 'Dewi Lestari'}
DEFAULTS = {'ms': ['Ditulis oleh Aisyah binti Musa'], 'id': ['Penulis:', 'Dewi Lestari']}


def credit_pdf(language='ms', *, credits=None, early='Penerbit Buku Ceria', y=300, gap=31,
               title=None, embedded=None):
    """An opening half-title, a blank sheet, the full title page and a story."""
    def center(page, value, top, size):
        box = fitz.Rect(45, top, 555, top + 2 * size)
        assert page.insert_textbox(box, value, fontsize=size, fontname='Times-Roman', align=1) >= 0

    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        if early is not None:
            center(page, 'Cerita Rakyat', 155, 32)
            for i, line in enumerate([early] if isinstance(early, str) else early):
                center(page, line, 300 + i * 31, 17)
        doc.new_page(width=600, height=800)
        page = doc.new_page(width=600, height=800)
        center(page, title or TITLES[language], 155, 32)
        for i, line in enumerate(DEFAULTS[language] if credits is None else credits):
            center(page, line, y + i * gap, 17)
        page = doc.new_page(width=600, height=800)
        page.insert_text((55, 120), 'Mira membawa dua buku ke rumah nenek.', fontsize=14)
        doc.xref_set_key(doc.pdf_catalog(), 'Lang', f'({language})')
        if embedded:
            doc.set_metadata(embedded)
        return doc.tobytes(deflate=True)


def detect(*args, **kwargs):
    with fitz.open(stream=credit_pdf(*args, **kwargs), filetype='pdf') as doc:
        return metadata.detect_document_metadata(doc, {'ocr': 'off'}, source_name='source.pdf')


@pytest.mark.parametrize('language,lines,name', [
    ('ms', ['Oleh Aisyah binti Musa'], 'Aisyah binti Musa'),
    ('ms', ['OLEH: Aisyah binti Musa'], 'Aisyah binti Musa'),
    ('ms', ['Ditulis oleh Aisyah binti Musa'], 'Aisyah binti Musa'),
    ('ms', ['Pengarang: Amir bin Adam'], 'Amir bin Adam'),
    ('ms', ['Penulis : A. Samad Said'], 'A. Samad Said'),
    ('ms', ['Oleh', 'Aisyah binti Musa'], 'Aisyah binti Musa'),
    ('ms', ['Pengarang:', 'Amir bin Adam'], 'Amir bin Adam'),
    ('id', ['Penulis: Dewi Lestari'], 'Dewi Lestari'),
    ('id', ['Penulis Dewi Lestari'], 'Dewi Lestari'),
    ('id', ['Oleh Dewi Lestari'], 'Dewi Lestari'),
    ('id', ['DITULIS OLEH: DEWI LESTARI'], 'DEWI LESTARI'),
    ('id', ['Penulis', 'Ayu'], 'Ayu'),
    ('id', ['Ditulis oleh:', 'Dewi Lestari'], 'Dewi Lestari'),
    ('id', ['Penulis: Dewi Lestari dan Rani Kusuma'], 'Dewi Lestari dan Rani Kusuma'),
    ('id', ['Penulis:', 'Dewi Lestari', 'dan Rani Kusuma'], 'Dewi Lestari dan Rani Kusuma'),
])
def test_explicit_credit_beats_the_half_title_and_keeps_the_evidence(language, lines, name):
    result = detect(language, early=[], credits=lines)
    assert result['title']['value'] == TITLES[language] and result['title']['page'] == 3
    assert result['author'] == {
        'value': name, 'source': 'page_text', 'confidence': 'high',
        'page': 3, 'evidence': ' '.join(lines),
    }
    assert result['search'] == {'pages_scanned': 3, 'total_pages': 4, 'complete': True, 'stop_reason': 'found'}


@pytest.mark.parametrize('line', [
    'Oleh: Aisyah binti Musa', 'Ditulis oleh Aisyah binti Musa',
    'Penulis: Aisyah binti Musa', 'Pengarang: Aisyah binti Musa',
])
def test_nearby_byline_is_not_part_of_the_subtitle(line):
    result = detect(early=None, credits=[line], y=213)
    assert result['title']['value'] == TITLES['ms']
    assert result['author']['value'] == NAMES['ms']


@pytest.mark.parametrize('early', [
    'Penerbit Buku Ceria', 'Terjemahan Oleh Aisyah binti Musa', 'Ilustrasi Oleh Mira Tan',
    'Penyunting Rini Wati', 'Oleh Sebab Itu', 'Oleh Kerana Hujan', 'Hak Cipta Terpelihara',
    'Oleh karena itu', 'Oleh Yang Demikian', 'Penulis Buku Ini', 'Penyusun Dodi Yuni',
    'Penerjemah Dian Sari', 'Diterbitkan Oleh Buku Ceria', 'Diterjemahkan Oleh Budi Mulia',
    ['Terjemahan oleh:', 'Aisyah binti Musa'], ['Ilustrasi oleh', 'Mira Tan'],
    ['Penyunting', 'Rini Wati'], ['Penulis:', 'Penerbit Buku Ceria'],
    ['Terjemahan', 'Oleh Aisyah binti Musa'], ['Ilustrasi', 'Oleh Mira Tan'],
    ['Diterjemahkan', 'Oleh Dewi Lestari'], 'Oleh Pihak Penerbit',
    ['Terjemahan', 'Oleh', 'Aisyah binti Musa'],
])
def test_non_authors_do_not_stop_search_before_a_later_credit(early):
    result = detect(early=early, credits=['By Aisyah binti Musa'])
    assert result['search']['pages_scanned'] == 3
    assert result['title']['value'] == TITLES['ms']
    assert result['author']['value'] == NAMES['ms'] and result['author']['page'] == 3


@pytest.mark.parametrize('lines,gap', [
    (['Penulis:', 'Dewi Lestari'], 110),
    (['Oleh', 'Mira Tan'], 105),
    (['Penulis:'], 31),
    (['Penulis: 2026'], 31),
    (['Pengarang: unknown'], 31),
    (['Oleh sebab itu'], 31),
    (['Oleh kerana hujan'], 31),
    (['Oleh karena itu'], 31),
    (['Penulis buku ini'], 31),
    (['Ditulis oleh kami semua'], 31),
    (['Penulis: Penerbit Buku Ceria'], 31),
    (['Oleh: Mira Tan.'], 31),
])
def test_missing_ambiguous_or_distant_names_do_not_become_guesses(lines, gap):
    result = detect('id', early=None, credits=lines, gap=gap)
    assert result['author']['value'] == ''
    assert result['search']['stop_reason'] == 'end'
    assert result['search']['pages_scanned'] == 4


@pytest.mark.parametrize('line', ['Penerbit Buku Ceria', 'Ilustrasi Oleh Mira Tan', 'Oleh sebab itu'])
def test_nearby_non_author_line_is_not_a_subtitle(line):
    result = detect(early=None, credits=[line], y=213)
    assert result['title']['value'] == TITLES['ms']
    assert result['author']['value'] == ''


def test_stacked_name_without_a_title_cannot_be_its_own_title():
    result = detect(early=None, title='Book', credits=['Penulis:', 'Dewi Lestari'])
    assert result['title']['source'] == 'filename'
    assert result['author']['value'] == ''


def test_neighboring_english_credit_retains_its_own_label():
    result = detect(early=None, credits=['Penulis', 'By Mira Tan'])
    assert result['author']['value'] == 'Mira Tan'
    assert result['author']['evidence'] == 'By Mira Tan'


def test_embedded_metadata_wins_and_a_matching_title_can_receive_a_credit():
    embedded = {'title': 'Karya Agung', 'author': 'Nur Hana'}
    result = detect(embedded=embedded)
    assert result['search']['pages_scanned'] == 0
    for field in embedded:
        assert result[field]['value'] == embedded[field] and result[field]['source'] == 'pdf_metadata'
    result = detect('id', embedded={'title': TITLES['id']})
    assert result['title']['source'] == 'pdf_metadata'
    assert result['author']['value'] == NAMES['id'] and result['author']['page'] == 3


@pytest.mark.parametrize('title', ['Karya Agung Melayu', 'Penulis dan Pembaca', 'Oleh Kerana Hujan'])
def test_title_words_are_not_always_credits(title):
    result = detect(title=title, early=None, credits=['By Nur Hana'])
    assert result['title']['value'] == title
    assert result['author']['value'] == 'Nur Hana'


@pytest.mark.parametrize('language,title,credit,name', [
    ('ar', 'نور القمر', 'تأليف أحمد محمد علي', 'أحمد محمد علي'),
    ('ms-Arab', 'ڤراهو کچيل ميرا', 'اوليه محمد بن عبدالله', 'محمد بن عبدالله'),
])
def test_mapped_arabic_and_jawi_credits_remain_intact(language, title, credit, name):
    with fitz.open() as doc:
        doc.new_page()
        doc.new_page()
        page = doc.new_page()
        typeset(page, 155, title, size=32)
        typeset(page, 300, credit, size=17)
        _map_glyphs(page, title + credit)
        doc.xref_set_key(doc.pdf_catalog(), 'Lang', f'({language})')
        payload = doc.tobytes(deflate=True)
    with fitz.open(stream=payload, filetype='pdf') as doc:
        result = metadata.detect_document_metadata(doc, {'ocr': 'off'})
    assert result['title']['value'] == title
    assert result['author']['value'] == name and result['author']['evidence'] == credit
    assert result['author']['confidence'] == 'high' and result['author']['page'] == 3


@pytest.mark.parametrize('language', ['ms', 'id'])
def test_credit_survives_import_and_both_packages(tmp_path, language):
    source = tmp_path / 'source.pdf'
    original = credit_pdf(language)
    source.write_bytes(original)
    settings = Settings(ocr='off').model_dump()
    book = extract_document(str(source), str(tmp_path / 'assets'), settings)
    assert book['metadata']['language'] == language
    assert book['metadata']['title'] == TITLES[language]
    assert book['metadata']['author'] == NAMES[language]
    assert book['metadata_detection']['author']['page'] == 3
    assert [b['text'] for chapter in book['chapters'] for b in chapter['blocks'] if b['source_page'] == 3] == [
        TITLES[language], ' '.join(DEFAULTS[language]),
    ]
    book.update(id=uuid4().hex, settings=settings)
    standard = epub.build_epub(book, tmp_path, tmp_path / 'story.epub')
    editions = [(standard, epub.validate_epub(standard))]
    if storage.tool_path('kepubify'):
        report = {}
        editions.append((epub.build_kepub(standard, tmp_path / 'story.kepub.epub', report), report))
    for path, validation in editions:
        assert validation['status'] == 'passed', validation['messages']
        if storage.epubcheck_paths():
            assert validation['engine'] == 'EPUBCheck'
            assert any('0 fatals / 0 errors / 0 warnings' in m for m in validation['messages'])
        fidelity.verify(book, tmp_path, path)
        with ZipFile(path) as archive:
            package = ET.fromstring(archive.read('EPUB/package.opf'))
        assert package.find('.//{*}title').text == TITLES[language]
        assert package.find('.//{*}creator').text == NAMES[language]
        assert package.find('.//{*}meta[@property="role"]').text == 'aut'
    assert source.read_bytes() == original


@pytest.mark.parametrize('language,code', [('ms', 'msa'), ('id', 'ind')])
def test_scanned_title_page_keeps_ocr_confidence(language, code):
    if storage.resolve_ocr_language(code) != code:
        pytest.skip(f'Install the {code} OCR data to check the scanned credit')
    with fitz.open(stream=credit_pdf(language), filetype='pdf') as original, fitz.open() as doc:
        doc.insert_pdf(original, from_page=0, to_page=1)
        page = doc.new_page(width=600, height=800)
        page.insert_image(page.rect, pixmap=original[2].get_pixmap(dpi=180))
        result = metadata.detect_document_metadata(doc, {'ocr_language': code})
    assert result['title']['value'] == TITLES[language]
    assert result['author'] == {
        'value': NAMES[language], 'source': 'ocr', 'confidence': 'medium',
        'page': 3, 'evidence': ' '.join(DEFAULTS[language]),
    }
