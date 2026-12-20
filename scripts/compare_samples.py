"""Compare two complete sample kits produced by scripts/check_samples.py --save-to."""
import argparse
from itertools import zip_longest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf

from backend.demo import SAMPLES
from scripts.check_samples import GRAPHICS, SIZES


def snapshots(path, graphic):
    """Use screen numbers starting at one. A missing destination gets zero."""
    with ZipFile(path) as archive:
        nav = ET.fromstring(archive.read('EPUB/nav.xhtml'))
    links = nav.findall(".//{*}nav[@{http://www.idpf.org/2007/ops}type='page-list']//{*}a")
    if not links:
        raise ValueError(f'Missing page list in {path.name}')
    targets = [(''.join(a.itertext()).strip(), 'EPUB/' + a.attrib['href']) for a in links]
    with pymupdf.open(path) as book:
        for width, height in SIZES:
            book.layout(width=width, height=height, fontsize=16)
            positions = []
            for name, href in targets:
                target = href.partition('#')[0] if graphic else href
                index = book.resolve_link(target)[0]
                positions.append((name, index + 1 if 0 <= index < len(book) else 0))
            screens = [page.get_pixmap(colorspace=pymupdf.csGRAY).digest for page in book]
            yield screens, positions


def compare(previous, current):
    matched = changed = 0
    resolved = destinations = 0
    moved = False
    for key in [*SAMPLES, 'note']:
        for suffix in ('.epub', '.kepub.epub'):
            name = key + suffix
            old = snapshots(previous / name, key in GRAPHICS)
            new = snapshots(current / name, key in GRAPHICS)
            for (width, height), (before, links), (after, new_links) in zip(SIZES, old, new):
                label = f'{name} {width}x{height}'
                different = [i for i, (a, b) in enumerate(zip_longest(before, after), 1) if a != b]
                if different:
                    print(label, 'changed screens', *different)
                changed += len(different)
                matched += max(len(before), len(after)) - len(different)
                if key not in GRAPHICS:
                    destinations += len(new_links)
                    resolved += sum(position > 0 for _, position in new_links)
                if links != new_links or any(not position for _, position in new_links):
                    print(label, 'source destinations', links, '->', new_links)
                    moved = True
    print(f'{matched} matching screens, {changed} changed or unmatched screens.')
    print(f'{resolved}/{destinations} reflowable source links resolved in the current kit.')
    return bool(changed or moved)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous', type=Path)
    parser.add_argument('current', type=Path)
    args = parser.parse_args()
    raise SystemExit(compare(args.previous, args.current))
