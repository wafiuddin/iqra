"""The book turns left-to-right while Arabic and Jawi paragraphs read right-to-left."""
from uuid import uuid4
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from backend import epub, fidelity, storage
from backend.extract import extract_document
from backend.models import Settings
from test_native_rtl import typeset
from test_rtl_epub import O, X, assert_links_resolve, contents, synthetic_book, text


LATIN = [
    'A short tale from the coast.',
    'On Saturday, Mira bought two books.',
    'Amir membeli dua biji mangga di pasar malam.',
    'Ia menemukan 36 kartu pos dari Bandung.',
]
ARABIC = [
    'رمز A4 وكتب EPUB 2026.',
    'رقم ٢٠٢٥ في يوم جميل.',
    'هُنا، يَومٌ جَميلٌ.',
    'هنا يفوز «عمرو» و(زيد).',
]
JAWI = [
    'ڤراهو کچيل ميرا.',
    'چريتا ڤوتيه.',
    'ايني بوکو دان PDF 2026.',
    'هنا باب بيت عمر وفيه طير صغير من نور وقمر.',
]
TITLES = ['By the sea', ARABIC[2], JAWI[0]]


def mixed_pdf(language='en'):
    with fitz.open() as pdf:
        page = pdf.new_page()
        for i, line in enumerate(LATIN):
            page.insert_text((50, 95 + 70 * i), line, fontsize=17)
        for paragraphs in (ARABIC, JAWI):
            page = pdf.new_page()
            for i, line in enumerate(paragraphs):
                typeset(page, 90 + 65 * i, line)
        pdf.set_toc([[1, title, i] for i, title in enumerate(TITLES, 1)])
        pdf.set_metadata(dict(author='Lina', title='Coastal Tales'))
        pdf.xref_set_key(pdf.pdf_catalog(), 'Lang', f'({language})')
        return pdf.tobytes(deflate=True)


def check_placement(path, width, height):
    """Check relative glyph positions, independent of the XHTML direction tags."""
    lines = {}
    with fitz.open(path) as book:
        book.layout(width=width, height=height, fontsize=14)
        for page in book:
            for block in page.get_text('rawdict')['blocks']:
                for line in block.get('lines', []):
                    chars = [char for span in line['spans'] for char in span['chars']]
                    value = ''.join(c['c'] for c in chars)
                    lines.setdefault(value, []).append([c['bbox'][0] for c in chars])
    mixed, = lines[ARABIC[0]]
    latin, = lines[LATIN[0]]
    assert mixed[4] < mixed[5]  # A4 stays in Latin order.
    assert mixed[0] > mixed[5] > mixed[-2] > mixed[-1]
    assert mixed[0] > width * .8 and latin[0] < width * .2
    quote, = lines[ARABIC[3]]
    assert quote[-6] > quote[-5] > quote[-2] > quote[-1]  # (زيد).
    heading, paragraph = lines[JAWI[0]]
    for jawi in (heading, paragraph):
        assert jawi[0] > width * .8 and jawi[-1] < jawi[-2]


@pytest.mark.parametrize('language, alignment', [('en', 'justify'), ('ms', 'left'), ('id', 'justify')])
def test_native_mixed_scripts_keep_language_turns_links_and_punctuation(tmp_path, language, alignment):
    source = tmp_path / 'coast.pdf'
    original = mixed_pdf(language)
    source.write_bytes(original)
    settings = Settings(cover_page=None, alignment=alignment).model_dump()
    book = extract_document(str(source), str(tmp_path / 'assets'), settings)
    assert book['metadata']['language'] == language
    assert book['stats']['preserved_pages'] == book['stats']['ocr_pages'] == 0
    assert [c['title'] for c in book['chapters']] == TITLES
    assert [[b['text'] for b in c['blocks']] for c in book['chapters']] == [LATIN, ARABIC, JAWI]
    book.update(id=uuid4().hex, settings=settings)
    standard = epub.build_epub(book, tmp_path, tmp_path / 'mixed.epub')
    editions = [(standard, epub.validate_epub(standard))]
    if storage.tool_path('kepubify'):
        report = {}
        editions.append((epub.build_kepub(standard, tmp_path / 'mixed.kepub.epub', report), report))
    for path, report in editions:
        if storage.epubcheck_paths():
            assert report['engine'] == 'EPUBCheck'
            assert any('0 fatals / 0 errors / 0 warnings' in item for item in report['messages'])
        assert epub.validate_structure(path) == []
        fidelity.verify(book, tmp_path, path)
        documents, package, css = contents(path)
        assert package.get('dir', 'ltr') == 'ltr'
        assert package.find(O + 'spine').get('page-progression-direction', 'ltr') == 'ltr'
        assert all(doc.get('lang') == language and doc.get('dir', 'ltr') == 'ltr'
                   for name, doc in documents.items() if name.startswith('EPUB/chapter-'))
        assert_links_resolve(documents)
        links = documents['EPUB/nav.xhtml'].findall('.//{*}nav[@id="toc"]//{*}a')
        assert [text(a) for a in links] == TITLES
        assert [a.get('href') for a in links] == [f'chapter-{n}.xhtml' for n in (1, 2, 3)]
        assert [a.get('dir', 'ltr') for a in links] == ['ltr', 'rtl', 'rtl']
        for n, expected in enumerate((LATIN, ARABIC, JAWI), 1):
            chapter = documents[f'EPUB/chapter-{n}.xhtml']
            paragraphs = list(chapter.iter(X + 'p'))
            assert [text(p) for p in paragraphs] == expected
            assert {p.get('dir', 'ltr') for p in paragraphs} == {'ltr' if n == 1 else 'rtl'}
            assert chapter.find('.//{*}h1').get('dir', 'ltr') == ('ltr' if n == 1 else 'rtl')
        with ZipFile(path) as archive:
            assert archive.read('EPUB/fonts/NotoNaskhArabic-Regular.otf').startswith(b'OTTO')
        assert 'SIL OPEN FONT LICENSE' in css
        for size in [(360, 740), (480, 640)]:
            check_placement(path, *size)
    assert source.read_bytes() == original


def test_right_to_left_page_turns_do_not_flip_latin_or_neutral_blocks(tmp_path):
    book = synthetic_book(tmp_path, 'ms', cover=False)
    book['settings']['page_direction'] = 'rtl'
    chapter = book['chapters'][1]
    lines = ['١٢ — «ڤراهو کچيل»', '2026 — Mira membaca «ڤراهو کچيل».', '(١٢٣)']
    chapter['blocks'] = [
        {'id': f'q{i}', 'source_page': 2, 'type': 'quote', 'text': line}
        for i, line in enumerate(lines)
    ]
    book['chapters'] = [chapter]
    path = epub.build_epub(book, tmp_path, tmp_path / 'turned.epub')
    documents, package, _ = contents(path)
    assert package.find(O + 'spine').get('page-progression-direction') == 'rtl'
    root = documents['EPUB/chapter-1.xhtml']
    assert root.get('lang') == 'ms' and root.get('dir', 'ltr') == 'ltr'
    quotes = root.findall('.//{*}blockquote/{*}p')
    assert [text(p) for p in quotes] == lines
    assert [p.get('dir', 'ltr') for p in quotes] == ['rtl', 'ltr', 'ltr']
