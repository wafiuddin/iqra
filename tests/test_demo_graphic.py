"""Check the graphic sources independently of the edition built from them."""
import pymupdf as fitz
import pytest

from backend.demo_graphic import SAMPLES, _panels, create_demo_pdf


@pytest.mark.parametrize('name,direction,opening', [
    ('comic', '/L2R', 'ONE LAST STAR TO POLISH. AH... CHOO! HEY! WAIT!'),
    ('manga', '/R2L', "EVEN THE MOON IS HIDING. FSSSH PAPER? DON'T GET WET!"),
])
def test_comic_and_manga_source_pages(tmp_path, name, direction, opening):
    source = tmp_path / f'{name}.pdf'
    create_demo_pdf(source, name)
    with fitz.open(source) as pdf:
        assert len(pdf) == 4
        assert pdf.metadata['title'] == SAMPLES[name].title
        assert pdf.metadata['author'] == 'Iqra Studio'
        assert pdf.xref_get_key(pdf.pdf_catalog(), 'Lang') == ('string', 'en')
        assert pdf.xref_get_key(pdf.pdf_catalog(), 'ViewerPreferences/Direction') == ('name', direction)
        assert ' '.join(pdf[1].get_text().split()) == opening
        assert pdf[3].get_text().strip().endswith('THE END')

        # The third page deliberately has no text layer. Check each panel
        # visually contains artwork even if the SVG renderer dropped a symbol.
        assert not pdf[2].get_text()
        (scan,) = pdf[2].get_image_info()
        assert fitz.Rect(scan['bbox']) == pdf[2].rect
        for sheet, page in enumerate(pdf, 1):
            panels = [fitz.Rect(box) for _, box in _panels(name, sheet)]
            for panel in panels:
                interior = panel + (4, 4, -4, -4)
                pixmap = page.get_pixmap(clip=interior, colorspace=fitz.csGRAY)
                assert max(pixmap.samples) - min(pixmap.samples) > 100, (sheet, panel)
            if sheet in (2, 4):
                blocks = page.get_text('dict', flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']
                dialogue = [span for block in blocks for line in block['lines'] for span in line['spans']]
                # Lettering must stay inside its own frame. A lost viewport
                # or an overlong line would clip in a real PDF reader.
                for panel in panels:
                    assert any(fitz.Rect(span['bbox']) in panel for span in dialogue)
                for span in dialogue:
                    assert round(span['size'], 3) >= 14
                    assert any(fitz.Rect(span['bbox']) in panel for panel in panels), span['text']
