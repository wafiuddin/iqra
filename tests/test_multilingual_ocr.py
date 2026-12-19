"""Real local OCR of original Malay and Indonesian image-only body pages."""
import collections
import re
import unicodedata

import pymupdf
import pytest

from backend.extract import extract_document
from backend.models import Settings
from backend.storage import ocr_directory


PASSAGES = {
    'msa': (
        'Pada waktu pagi, beberapa pembaca berjalan ke perpustakaan desa. '
        'Mereka membawa buku cerita dan berbual tentang perjalanan yang panjang.\n\n'
        'Di halaman sekolah, murid-murid menanam pokok bunga. Seorang guru '
        'menyediakan air supaya tanaman itu terus subur pada musim panas.\n\n'
        'Selepas membaca, kami menyusun semula buku di atas rak. Ruang bacaan '
        'yang bersih menjadikan suasana lebih tenang dan selesa.'
    ),
    'ind': (
        'Pada pagi hari, beberapa pembaca berjalan menuju perpustakaan desa. '
        'Mereka membawa buku cerita dan berbincang tentang perjalanan yang panjang.\n\n'
        'Di halaman sekolah, para siswa menanam pohon bunga. Seorang guru '
        'menyediakan air agar tanaman itu tetap tumbuh pada musim kemarau.\n\n'
        'Setelah membaca, kami menyusun kembali buku di atas rak. Ruang baca '
        'yang bersih membuat suasana menjadi lebih tenang dan nyaman.'
    ),
}
DISTINCTIVE_WORDS = {
    'msa': {'berbual', 'murid', 'pokok', 'supaya', 'subur', 'selepas', 'semula', 'selesa'},
    'ind': {'menuju', 'berbincang', 'siswa', 'pohon', 'agar', 'kemarau', 'setelah', 'nyaman'},
}


def image_only_pdf(path, text):
    # Helvetica is a PDF base font supplied by MuPDF, not an OS font dependency.
    with pymupdf.open() as original:
        page = original.new_page(width=600, height=800)
        spare = page.insert_textbox(pymupdf.Rect(60, 110, 540, 700), text,
                                    fontsize=18, fontname='helv', lineheight=1.55)
        assert spare >= 0, 'The original fixture text must fit before rasterization'
        pixels = page.get_pixmap(dpi=200, colorspace=pymupdf.csRGB, alpha=False)
        with pymupdf.open() as scanned:
            target = scanned.new_page(width=600, height=800)
            target.insert_image(target.rect, pixmap=pixels)
            scanned.save(path)
    with pymupdf.open(path) as scanned:
        assert not scanned[0].get_text().strip()
        assert len(scanned[0].get_images()) == 1


def words(text):
    return collections.Counter(re.findall(r'[^\W\d_]+', unicodedata.normalize('NFKC', text).casefold()))


@pytest.mark.parametrize('language', ['msa', 'ind'])
@pytest.mark.parametrize('recognition', ['explicit', 'auto'])
def test_local_language_ocr_produces_editable_body_with_review_note(tmp_path, language, recognition):
    tessdata = ocr_directory()
    required = ['eng', 'msa', 'ind'] if recognition == 'auto' else [language]
    missing = [code for code in required if not (tessdata / (code + '.traineddata')).is_file()]
    if missing:
        pytest.skip('Local OCR data missing: ' + ', '.join(missing)
                    + '; install with scripts/bootstrap_tools.py --languages eng,msa,ind')

    source = tmp_path / 'original-language-scan.pdf'
    image_only_pdf(source, PASSAGES[language])
    settings = Settings(ocr='auto', ocr_language='auto' if recognition == 'auto' else language,
                        cover_page=None).model_dump()
    result = extract_document(str(source), str(tmp_path / 'assets'), settings)
    paragraphs = [block for chapter in result['chapters'] for block in chapter['blocks']
                  if block['type'] == 'paragraph']
    expected_paragraphs = PASSAGES[language].split('\n\n')
    assert len(paragraphs) == len(expected_paragraphs), 'Keep paragraph breaks while joining wrapped scan lines'
    for paragraph, source_text in zip(paragraphs, expected_paragraphs):
        assert paragraph['text'].split()[0] == source_text.split()[0]
    assert all(block['source_page'] == 1 and isinstance(block['text'], str) for block in paragraphs)
    observed = words(' '.join(block['text'] for block in paragraphs))
    expected = words(PASSAGES[language])
    retained = sum((expected & observed).values()) / sum(expected.values())
    assert retained >= .90, {'retained_fraction': retained, 'missing_words': dict(expected - observed)}
    assert len(DISTINCTIVE_WORDS[language] & observed.keys()) >= 6
    assert result['stats']['ocr_pages'] == 1
    assert result['stats']['preserved_pages'] == 0
    assert any(warning['code'] == 'ocr_review' and warning['pages'] == [1]
               and warning['severity'] == 'warning' for warning in result['warnings'])
    assert not any(warning['code'] in {'ocr_unavailable', 'ocr_failed'} for warning in result['warnings'])
