"""Read native Arabic-script PDFs through the regular import path."""
import pymupdf as fitz
import pytest

from backend.extract import extract_document
from backend.models import Settings


def typeset(page, y, text, *, size=18, x0=45, x1=540):
    spare, _ = page.insert_htmlbox(
        fitz.Rect(x0, y, x1, y + 70), f'<div dir="rtl">{text}</div>',
        css=f'body, div {{margin:0; text-align:start; font-size:{size}pt; line-height:1.8;}}',
        scale_low=1)
    assert spare >= 0


def convert(doc, tmp_path, **settings):
    source = tmp_path / 'fixture.pdf'
    doc.save(source)
    book = extract_document(str(source), str(tmp_path / 'assets'),
                            Settings(cover_page=None, **settings).model_dump())
    assert book['stats']['ocr_pages'] == 0
    return book, [b for chapter in book['chapters'] for b in chapter['blocks']]


def test_native_joins_mixed_fragments_and_keeps_digits_marks_and_formatting(tmp_path):
    with fitz.open() as doc:
        page = doc.new_page()
        typeset(page, 90, 'رمز A4 وكتب <strong>EPUB 2026</strong>.')
        typeset(page, 155, 'رقم ٢٠٢٥ في يوم جميل.')
        typeset(page, 220, 'هُنا، يَومٌ جَميلٌ.')
        typeset(page, 285, 'هنا يفوز «عمرو» و(زيد).')
        book, blocks = convert(doc, tmp_path)
    assert book['metadata']['language'] == 'ar'
    assert book['stats']['preserved_pages'] == 0
    assert [b['text'] for b in blocks] == [
        'رمز A4 وكتب EPUB 2026.', 'رقم ٢٠٢٥ في يوم جميل.', 'هُنا، يَومٌ جَميلٌ.', 'هنا يفوز «عمرو» و(زيد).']
    assert ''.join(run['text'] for run in blocks[0]['runs'] if run.get('bold')) == 'EPUB 2026'
    assert not any(run.get('superscript') for block in blocks for run in block.get('runs', []))


def test_native_distinguishes_number_separators_from_adjacent_rtl_values(tmp_path):
    values = ['2025-2026', '١٢٣ ٤٥٦', '1,234.56', '١٬٢٣٤٫٥٦', '٢٣:١٠',
              '2026 EPUB', 'EPUB 2026', 'PDF, EPUB', 'ABC ١٢٣', '١٢٣ ABC']
    phrases = [f'عمر {value} في كتاب جميل ونور مبين.' for value in values]
    with fitz.open() as doc:
        page = doc.new_page()
        for i, phrase in enumerate(phrases):
            typeset(page, 70 + i * 65, phrase)
        book, blocks = convert(doc, tmp_path)
    assert book['stats']['preserved_pages'] == 0
    assert [b['text'] for b in blocks] == phrases


def test_native_restores_mirrored_quotations_even_when_wrapped(tmp_path):
    with fitz.open() as doc:
        page = doc.new_page()
        typeset(page, 90, 'هنا يفوز «عمرو» و«زيد».')
        typeset(page, 155, 'هنا يفوز «عمرو')
        typeset(page, 220, 'وزيد» في يوم جميل.')
        book, blocks = convert(doc, tmp_path)
    assert book['stats']['preserved_pages'] == 0
    assert ' '.join(b['text'] for b in blocks) == 'هنا يفوز «عمرو» و«زيد». هنا يفوز «عمرو وزيد» في يوم جميل.'


def test_native_jawi_preserves_letters_and_detects_title_on_page_three(tmp_path):
    with fitz.open() as doc:
        doc.new_page()
        doc.new_page()
        page = doc.new_page()
        typeset(page, 130, 'ڤراهو کچيل ميرا', size=32)
        typeset(page, 250, 'چريتا ڤوتيه.')
        doc.set_metadata({'author': 'Mira Tan'})
        book, blocks = convert(doc, tmp_path)
    assert book['metadata']['language'] == 'ms-Arab'
    assert book['metadata']['title'] == 'ڤراهو کچيل ميرا'
    assert book['metadata_detection']['title']['page'] == 3
    assert book['metadata_detection']['title']['source'] == 'page_text'
    assert [block['text'] for block in blocks] == ['ڤراهو کچيل ميرا', 'چريتا ڤوتيه.']


@pytest.mark.parametrize('unsafe', ['cid', 'isolated', 'parallel'])
def test_ambiguous_native_pages_keep_their_original_appearance(tmp_path, unsafe):
    with fitz.open() as doc:
        page = doc.new_page()
        if unsafe == 'cid':
            # MuPDF's bundled font lacks a mapping for this contextual lam.
            # A glyph ID must not masquerade as a Latin letter in the title.
            typeset(page, 100, 'قصة قلم جديد', size=30)
            assert '\ufffd' in page.get_text(flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_CID_FOR_UNKNOWN_UNICODE)
        elif unsafe == 'isolated':
            font = fitz.Font(script=fitz.UCDN_SCRIPT_ARABIC)
            page.insert_font(fontname='testarabic', fontbuffer=font.buffer)
            page.insert_text((40, 100), 'كتاب جميل ونور مبين.', fontsize=18, fontname='testarabic')
        else:
            typeset(page, 100, 'مدرسة عمر', x0=40, x1=200)
            typeset(page, 100, 'كتاب جميل', x0=345, x1=540)
        book, blocks = convert(doc, tmp_path)
    assert book['stats']['preserved_pages'] == 1
    assert [b['type'] for b in blocks] == ['image']
    assert 'rtl_review' in {w['code'] for w in book['warnings']}
    if unsafe == 'cid':
        assert book['metadata_detection']['title']['source'] == 'filename'


@pytest.mark.parametrize('ending,indent,joined', [('', 0, True), ('؟', 0, False), ('', 25, False)])
def test_page_turn_joins_only_unfinished_right_aligned_prose(tmp_path, ending, indent, joined):
    previous = 'هنا باب بيت عمر وفيه طير صغير من نور وقمر' + ending
    following = 'وهو في بيت صديقه.'
    with fitz.open() as doc:
        first = doc.new_page()
        typeset(first, 660, previous)
        second = doc.new_page()
        typeset(second, 90, following, x1=540 - indent)
        typeset(second, 150, 'هذه قصة في كتاب جديد وبه خبر صغير.')
        typeset(second, 210, 'في أجمل صباح.')
        _, blocks = convert(doc, tmp_path)
    if joined:
        assert blocks[0]['text'] == previous + ' ' + following
    else:
        assert [block['text'] for block in blocks[:2]] == [previous, following]
