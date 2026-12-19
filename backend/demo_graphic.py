"""Draw two original, short sequential-art PDFs from local vector artwork."""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple


class GraphicStory(NamedTuple):
    title: str
    description: str


SAMPLES = {
    'comic': GraphicStory(
        'Bolt and the Last Star',
        'A little robot chases a runaway star across the night sky.',
    ),
    'manga': GraphicStory(
        'The Paper Crane',
        'A fox follows a paper bird through a moonlit storm. Read right to left.',
    ),
}

# Each interior has four panels in three rows. The two small panels occupy
# either the first or the second row. IDs in the artwork follow reading order.
# (top row height, middle row height, split row number)
_LAYOUTS = {
    'comic': ((184, 176, 2), (300, 180, 2), (162, 116, 1)),
    'manga': ((218, 112, 1), (324, 160, 2), (185, 160, 2)),
}


def _panels(sample: str, sheet: int):
    if sheet == 1:
        yield 'cover', (0, 0, 432, 648)
        return
    top, middle, pair = _LAYOUTS[sample][sheet - 2]
    labels = iter('abcd')
    y = 12
    for row, height in enumerate((top, middle, 608 - top - middle), 1):
        if row == pair:
            columns = ((220, 200), (12, 200)) if sample == 'manga' else ((12, 200), (220, 200))
        else:
            columns = ((12, 408),)
        for x, width in columns:
            yield f'p{sheet}{next(labels)}', (x, y, x + width, y + height)
        y += height + 8


def create_demo_pdf(path: str | Path, sample: str) -> None:
    """Keep the cover and outer pages vector. The action page models a scan."""
    import pymupdf as fitz

    story = SAMPLES[sample]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    artwork = Path(__file__).with_name('artwork') / f'{sample}.svg'
    source = artwork.read_text(encoding='utf-8')
    definitions = source[source.index('<defs>'):source.index('</defs>') + len('</defs>')]
    with fitz.open() as doc:
        doc.set_metadata({
            'title': story.title, 'subject': story.description, 'author': 'Iqra Studio',
            'keywords': f'{sample},illustration,fiction',
        })
        catalog = doc.pdf_catalog()
        doc.xref_set_key(catalog, 'Lang', '(en)')
        direction = 'R2L' if sample == 'manga' else 'L2R'
        doc.xref_set_key(catalog, 'ViewerPreferences', f'<</Direction /{direction}>>')
        for sheet in range(1, 5):
            page = doc.new_page(width=432, height=648)
            for panel, position in _panels(sample, sheet):
                area = fitz.Rect(position)
                # Separate viewports crop objects that run off the panel edge,
                # keeping the gutters white and the dialogue searchable.
                svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                       f'width="{area.width}" height="{area.height}">{definitions}'
                       f'<use xlink:href="#{panel}"/></svg>')
                with fitz.open(stream=svg.encode(), filetype='svg') as art:
                    with fitz.open(stream=art.convert_to_pdf(), filetype='pdf') as source_doc:
                        page.show_pdf_page(area, source_doc)
                if sheet > 1:
                    page.draw_rect(area, color=(0, 0, 0), width=2)
            if sheet == 3:
                bitmap = page.get_pixmap(matrix=fitz.Matrix(3, 3))
                doc.delete_page(-1)
                scan = doc.new_page(width=432, height=648)
                scan.insert_image(scan.rect, pixmap=bitmap)
        doc.save(path, garbage=4, deflate=True)
