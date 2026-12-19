"""Validate native Arabic-script text against its PDF glyph positions.

PDF text operators can follow visual order, logical order, or both on one
baseline. Only rebuild simple horizontal Arabic or Jawi lines whose geometry
and Unicode mappings agree. Leave complex pages to the normal image fallback.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

import pymupdf as fitz

from .rtl_ocr import ARABIC


@dataclass
class _Glyph:
    text: str
    left: float
    right: float
    size: float
    flags: int
    index: int


def _presentation(char):
    # Restrict compatibility normalization to Arabic presentation forms.
    # For instance, keep superscripts, fractions and non-Arabic symbols intact.
    if '\ufb50' <= char <= '\ufdff' or '\ufe70' <= char <= '\ufefc':
        return unicodedata.normalize('NFKC', char)
    return char


def _glyphs(row):
    glyphs = []
    contextual = isolated = False
    for line in row:
        if abs(line['dir'][1]) > .01 or line['dir'][0] < 0:
            return None
        for span in line['spans']:
            for char in span['chars']:
                c = char['c']
                if char.get('synthetic') and c.isspace():
                    # Ghost spaces after Arabic vowel marks and around numbers
                    # can overlap real letters. Measure actual gaps below.
                    continue
                if c == '\ufffd' or unicodedata.category(c).startswith('C'):
                    return None
                left, _, right, _ = char['bbox']
                if unicodedata.combining(c):
                    # Marks are often displaced upward, which MuPDF reports
                    # as superscript. Keep them attached to their own letter.
                    if not glyphs or not ARABIC.search(glyphs[-1].text):
                        return None
                    base = glyphs[-1]
                    if not base.left - 1 <= left <= base.right + 1:
                        return None
                    base.text += c
                else:
                    if c.isalpha() and ARABIC.fullmatch(c):
                        if unicodedata.decomposition(c).startswith('<isolated>'):
                            isolated = True
                        else:
                            contextual = True
                    elif c.isalpha() and 'LATIN' not in unicodedata.name(c, ''):
                        return None
                    glyphs.append(_Glyph(_presentation(c), left, right, span['size'], span['flags'], len(glyphs)))
    # A PDF with only isolated presentation forms may have painted logical
    # Arabic letters with a left-to-right typesetter. Order is unverifiable.
    if isolated and not contextual:
        return None
    return glyphs


def _restore_ltr(ordered):
    # Walk the row from the right. Arabic-Indic digits stay separate from
    # Latin letters, unlike European digits in labels such as "EPUB 2026".
    def direction(glyph):
        c = glyph.text[0]
        if c.isdecimal():
            return 'N' if unicodedata.bidirectional(c) == 'AN' else 'D'
        if c.isalpha() and unicodedata.bidirectional(c) == 'L':
            return 'L'
        return c if c in ' .,:/-+@&،٫٬' else '_'

    kinds = ''.join(map(direction, ordered))
    for match in re.finditer(r'[LD]+(?:[ .,:/+@&،٫٬-]+[LD]+)*|N+(?:[.,:/،٫٬]N+)*', kinds):
        start, end = match.span()
        if 'L' not in match[0]:
            # A decimal, thousands separator or time belongs to one number.
            # In Arabic prose, spaces and dashes separate numbers in RTL order.
            for number in re.finditer(r'[ND]+(?:[.,:/،٫٬][ND]+)*', match[0]):
                a, b = start + number.start(), start + number.end()
                ordered[a:b] = reversed(ordered[a:b])
            continue
        run = ordered[start:end]
        # A date before an English name can have the same glyph positions as
        # a date after it. Use the PDF's order if the run is contiguous and
        # its letters and digits are emitted left to right within each word.
        source = sorted(run, key=lambda g: g.index)
        contiguous = source[-1].index - source[0].index + 1 == len(run)
        if contiguous and all(a.left < b.left for a, b in zip(source, source[1:])
                              if a.text.isalnum() and b.text.isalnum()):
            ordered[start:end] = source
        else:
            ordered[start:end] = reversed(run)


def _validated_row(row):
    glyphs = _glyphs(row)
    if not glyphs:
        return None
    # A zero-advance alef can be emitted before or after the lam depending
    # on the PDF's ReversedChars span. Match only the same ligature boundary.
    for index, glyph in enumerate(glyphs):
        if glyph.right - glyph.left >= .01:
            continue
        if glyph.text not in ('ا', 'أ', 'إ', 'آ'):
            return None
        if index and glyphs[index - 1].text == 'ل' and abs(glyph.left - glyphs[index - 1].left) < .2:
            base = glyphs[index - 1]
        elif (index + 1 < len(glyphs) and glyphs[index + 1].text == 'ل'
              and abs(glyph.left - glyphs[index + 1].right) < .2):
            base = glyphs[index + 1]
        else:
            return None
        base.text += glyph.text
        glyph.text = ''
    ordered = sorted((g for g in glyphs if g.text), key=lambda g: -g.left)
    for right, left in zip(ordered, ordered[1:]):
        gap = right.left - left.right
        if not -.14 * right.size <= gap <= .15 * right.size:
            # Gaps without actual spaces could be separate columns or labels.
            return None
    _restore_ltr(ordered)
    text = ''.join(g.text for g in ordered)
    if (not ARABIC.search(text) or len(ARABIC.findall(text)) * 2 < sum(c.isalpha() for c in text)
            or text.lstrip().startswith(('.', '؟', '،', '؛'))):
        return None
    for opening, closing in ('()', '[]', '{}', '«»'):
        if opening not in text and closing not in text:
            continue
        if text.count(opening) + text.count(closing) == 1:
            # On a line-wrapped quotation, only repair a mirrored mark
            # when a word boundary clearly indicates which side it belongs to.
            i = next(i for i, g in enumerate(ordered) if g.text in (opening, closing))
            before = i == 0 or ordered[i - 1].text.isspace()
            after = i + 1 == len(ordered) or ordered[i + 1].text[0] in ' .,،:!؟؛۔'
            if before != after:
                ordered[i].text = opening if before else closing
            continue
        pairs = ''.join(c for c in text if c in (opening, closing))
        if pairs not in ((opening + closing) * (len(pairs) // 2), (closing + opening) * (len(pairs) // 2)):
            return None
        if pairs.startswith(closing):
            for g in ordered:
                if g.text in (opening, closing):
                    g.text = closing if g.text == opening else opening
    spans = []
    for g in ordered:
        if spans and spans[-1]['flags'] == g.flags and spans[-1]['size'] == g.size:
            spans[-1]['text'] += g.text
        else:
            spans.append({'text': g.text, 'size': g.size, 'flags': g.flags})
    bounds = fitz.Rect(row[0]['bbox'])
    for line in row[1:]:
        bounds |= fitz.Rect(line['bbox'])
    return {'bbox': tuple(bounds), 'spans': spans, 'dir': (1, 0), '_logical': True}


def native_text_dict(page, flags):
    """Return the normal text dictionary with validated RTL rows substituted."""
    data = page.get_text('dict', flags=flags, sort=False)
    rtl = [line for b in data['blocks'] for line in b.get('lines', [])
           if any(ARABIC.search(span['text']) for span in line['spans'])]
    if not rtl:
        return data
    for line in rtl:
        line['_logical'] = False
    # Without a ToUnicode mapping the default extractor can emit a glyph ID
    # as an unrelated printable character. Never trust such a row for reflow.
    raw = page.get_text('rawdict', flags=flags & ~fitz.TEXT_CID_FOR_UNKNOWN_UNICODE, sort=False)
    for block, source in zip(data['blocks'], raw['blocks']):
        lines = block.get('lines', [])
        original = source.get('lines', [])
        if not lines or len(lines) != len(original) or any(not l['spans'] for l in original):
            continue
        result = []
        i = 0
        while i < len(lines):
            # MuPDF splits the two sides of an inline number or an English
            # word into separate "lines" even though the baselines match.
            first = original[i]['spans'][0]
            end = i + 1
            while (end < len(lines) and
                   abs(original[end]['spans'][0]['origin'][1] - first['origin'][1]) < first['size'] * .15):
                end += 1
            row = lines[i:end]
            if any('_logical' in line for line in row):
                rebuilt = _validated_row(original[i:end])
                if rebuilt:
                    row = [rebuilt]
                else:
                    for line in row:
                        line['_logical'] = False
            result.extend(row)
            i = end
        block['lines'] = result
    return data
