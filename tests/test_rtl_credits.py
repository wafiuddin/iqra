"""Selectable Arabic and Jawi author credits beyond a half-title."""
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


TITLES = {'ar': 'نور القمر', 'ms-Arab': 'ڤراهو کچيل ميرا'}
NAMES = {'ar': 'عمر بن علي', 'ms-Arab': 'محمد بن عبدالله'}
DEFAULTS = {'ar': ['من تأليف عمر بن علي'], 'ms-Arab': ['ڤنوليس:', 'محمد بن عبدالله']}


def credit_pdf(language='ar', *, credits=None, gap=37, right=540, mapped=True, early=None):
    """A half-title and a blank sheet precede the full title page and story."""
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        typeset(page, 150, 'نور وقمر', size=32)
        for index, text in enumerate(early or []):
            typeset(page, 300 + 37 * index, text)
        _map_glyphs(page, 'نور وقمر' + ''.join(early or []))
        doc.new_page(width=600, height=800)
        page = doc.new_page(width=600, height=800)
        lines = DEFAULTS[language] if credits is None else credits
        typeset(page, 155, TITLES[language], size=32)
        for index, text in enumerate(lines):
            typeset(page, 300 + gap * index, text, x1=right if index else 540)
        # The stock typesetter leaves holes in the Unicode mapping for lam.
        # Supply a known mapping only for the generated fixture.
        if mapped:
            _map_glyphs(page, TITLES[language] + ''.join(lines))
        else:
            assert '\ufffd' in page.get_text(flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_CID_FOR_UNKNOWN_UNICODE)
        page = doc.new_page(width=600, height=800)
        typeset(page, 105, 'هنا باب بيت عمر وفيه طير صغير من نور وقمر.')
        doc.xref_set_key(doc.pdf_catalog(), 'Lang', f'({language})')
        return doc.tobytes(deflate=True)


def detect(*args, **kwargs):
    with fitz.open(stream=credit_pdf(*args, **kwargs), filetype='pdf') as doc:
        return metadata.detect_document_metadata(doc, {'ocr': 'off'})


@pytest.mark.parametrize('language,label,name', [
    ('ar', 'من تأليف', 'عمر بن علي'),
    ('ar', 'من تاليف', 'أحمد محمد علي'),
    ('ar', 'مِنْ تَأْلِيفِ', 'عمر بن علي'),
    ('ar', 'للمؤلف', 'محمد بن عبد الله'),
    ('ar', 'للمؤلفة', 'فاطمة أحمد'),
    ('ar', 'بقلم', 'عمر بن علي'),
    ('ar', 'تأليف', 'أحمد محمد علي'),
    ('ms-Arab', 'دتوليس اوليه', 'محمد بن عبدالله'),
    ('ms-Arab', 'ديتوليس اوليه', 'محمد بن عبدالله'),
    ('ms-Arab', 'ڤنوليس', 'محمد بن عبدالله'),
    ('ms-Arab', 'ڤڠارڠ', 'محمد بن عبدالله'),
    ('ms-Arab', 'اوليه', 'محمد بن عبدالله'),
])
@pytest.mark.parametrize('stacked', [False, True])
def test_full_title_and_name_come_from_the_same_page(language, label, name, stacked):
    lines = [label + ':', name] if stacked else [label + ' ' + name]
    result = detect(language, credits=lines)
    assert result['title']['value'] == TITLES[language] and result['title']['page'] == 3
    assert result['author'] == {
        'value': name, 'source': 'page_text', 'confidence': 'high',
        'page': 3, 'evidence': ' '.join(lines),
    }
    assert result['search'] == {'pages_scanned': 3, 'total_pages': 4, 'complete': True, 'stop_reason': 'found'}


@pytest.mark.parametrize('language,early', [
    ('ar', ['من تأليف هذا الكتاب']), ('ar', ['من تأليف دار النشر']),
    ('ar', ['من تأليف قسم الترجمة']), ('ar', ['للمؤلف كتب أخرى']),
    ('ar', ['للمؤلف أيضاً']), ('ar', ['للمؤلف الحق في النشر']),
    ('ar', ['للمؤلفة مؤلفات أخرى']), ('ar', ['من تأليفات محمد علي']),
    ('ar', ['المؤلف يشرح تاريخ المدينة']), ('ar', ['عمر بن علي']),
    ('ar', ['ترجمة عمر بن علي']), ('ar', ['ترجمة', 'بقلم عمر بن علي']),
    ('ar', ['تقديم', 'بقلم', 'عمر بن علي']),
    ('ar', ['للمؤلف أعمال أخرى']), ('ar', ['للمؤلف عدة كتب']),
    ('ar', ['للمؤلف إصدارات أخرى']), ('ar', ['من تأليف وترجمة عبد الله']),
    ('ar', ['من تأليف عمر بن علي وترجمة مريم حسن']),
    ('ms-Arab', ['اوليه سباب ايت']), ('ms-Arab', ['ڤنوليس بوکو اين']),
    ('ms-Arab', ['ڤنوليس يڠ بايق']), ('ms-Arab', ['ڤنوليس: ڤنربيت بوکو']),
    ('ms-Arab', ['ترجمهن', 'اوليه محمد بن عبدالله']),
    ('ms-Arab', ['ترجمهن', 'اوليه:', 'محمد بن عبدالله']),
    ('ms-Arab', ['ڤنوليس ايني']), ('ms-Arab', ['ڤنوليس دان ڤنربيت']),
    ('ms-Arab', ['ڤنوليس: محمد بن عبدالله دان ترجمهن احمد']),
])
def test_other_roles_and_prose_do_not_stop_the_search(language, early):
    # Use a previously supported label on page 3 to isolate false matches on page 1.
    credit = ('تأليف ' if language == 'ar' else 'اوليه ') + NAMES[language]
    result = detect(language, early=early, credits=[credit])
    assert result['title']['value'] == TITLES[language] and result['title']['page'] == 3
    assert result['author']['value'] == NAMES[language] and result['author']['page'] == 3


@pytest.mark.parametrize('language,label', [
    ('ar', 'من تأليف'), ('ar', 'للمؤلف'), ('ar', 'تأليف'),
    ('ms-Arab', 'ڤنوليس'), ('ms-Arab', 'اوليه'),
])
@pytest.mark.parametrize('options', [{'gap': 135}, {'right': 360}, {'gap': 15}])
def test_a_name_in_a_different_position_cannot_supply_the_credit(language, label, options):
    result = detect(language, credits=[label + ':', NAMES[language]], **options)
    assert result['author']['value'] == ''
    assert result['search']['stop_reason'] == 'end'
    assert result['search']['pages_scanned'] == 4


@pytest.mark.parametrize('language', ['ar', 'ms-Arab'])
def test_missing_unicode_map_cannot_supply_a_printed_credit(language):
    result = detect(language, mapped=False)
    assert result['author']['value'] == '' and result['search']['stop_reason'] == 'end'


@pytest.mark.parametrize('label,name', [('تأليف', 'عمر بن علي'), ('ڤنوليس', 'محمد بن عبدالله')])
def test_stacked_name_cannot_be_its_own_title(label, name):
    with fitz.open() as doc:
        page = doc.new_page()
        typeset(page, 160, label, size=18)
        typeset(page, 197, name, size=18)
        _map_glyphs(page, label + name)
        payload = doc.tobytes(deflate=True)
    with fitz.open(stream=payload, filetype='pdf') as doc:
        result = metadata.detect_document_metadata(doc, {'ocr': 'off'})
    assert result['title']['source'] == 'filename' and result['author']['value'] == ''


@pytest.mark.parametrize('language', ['ar', 'ms-Arab'])
def test_complete_credit_and_content_survive_both_downloads(tmp_path, language):
    source = tmp_path / 'source.pdf'
    original = credit_pdf(language)
    source.write_bytes(original)
    settings = Settings(ocr='off').model_dump()
    book = extract_document(str(source), str(tmp_path / 'assets'), settings)
    assert book['metadata']['language'] == language
    assert book['metadata']['title'] == TITLES[language]
    assert book['metadata']['author'] == NAMES[language]
    assert book['metadata_detection']['author']['page'] == 3
    assert book['stats']['preserved_pages'] == book['stats']['ocr_pages'] == 0
    assert [b['text'] for c in book['chapters'] for b in c['blocks'] if b['source_page'] == 3] == [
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
        creator = package.find('.//{*}creator')
        assert creator.text == NAMES[language] and creator.get('dir') == 'rtl'
        assert package.find('.//{*}meta[@property="role"]').text == 'aut'
        assert package.find('{*}spine').get('page-progression-direction') == 'rtl'
    assert source.read_bytes() == original
