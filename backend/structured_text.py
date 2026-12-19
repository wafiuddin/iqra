"""Conservative refinements for isolated subheads and simple label/value rows.

This deliberately does not infer general tables. Date/event rows need repeated
alignment; other rosters need an introductory structural cue and repeated pairs.
TOC and index handlers must take precedence over this helper.
"""
from __future__ import annotations

import collections
import re
from copy import deepcopy

DATE = re.compile(r"^((?:1[5-9]|20)\d{2}(?:\s*[–—-]\s*(?:\d{4}|\d{2}))?)(?:\s+|$)")
ROSTER_CUE = re.compile(r"\b(?:as follows|following (?:people|members|roles|offices)|cabinet|roster|staff roles|office holders|directory|portfolios)\b", re.I)


def _slice_runs(runs, start, end=None):
    result = []
    offset = 0
    for run in runs:
        text = run['text']
        left = max(0, start - offset)
        right = len(text) if end is None else min(len(text), end - offset)
        if right > left:
            result.append({**run, 'text': text[left:right]})
        offset += len(text)
    while result and not result[0]['text'].strip():
        result.pop(0)
    while result and not result[-1]['text'].strip():
        result.pop()
    if result:
        result[0]['text'] = result[0]['text'].lstrip()
        result[-1]['text'] = result[-1]['text'].rstrip()
    return [r for r in result if r['text']]


def _baseline_rows(lines):
    rows = []
    for line in sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0])):
        for row in rows[-2:]:
            if abs(row[0]['bbox'][1] - line['bbox'][1]) <= max(1.5, line['size'] * .18):
                row.append(line)
                break
        else:
            rows.append([line])
    return [sorted(row, key=lambda l: l['bbox'][0]) for row in rows]


def _date_rows(lines, body_size):
    candidates = [(line, DATE.match(line['text'])) for line in lines if DATE.match(line['text'])]
    if len(candidates) < 2:
        return []
    positions = collections.Counter(round(line['bbox'][0] / 3) for line, _ in candidates)
    left_key, count = positions.most_common(1)[0]
    if count < 2:
        return []
    left = left_key * 3
    candidates = sorted([(l, m) for l, m in candidates if abs(l['bbox'][0] - left) <= 3], key=lambda pair: pair[0]['bbox'][1])
    body_positions = collections.Counter(round(l['bbox'][0] / 3) for l in lines
        if l['bbox'][0] > left + body_size * 2 and not DATE.match(l['text']) and abs(l['size'] - body_size) < body_size * .2)
    if not body_positions:
        return []
    body_key, count = body_positions.most_common(1)[0]
    if count < (6 if len(candidates) == 2 else 3):
        return []
    body_left = body_key * 3
    rows = []
    for index, (label, match) in enumerate(candidates):
        top = label['bbox'][1]
        end = candidates[index + 1][0]['bbox'][1] - 1 if index + 1 < len(candidates) else float('inf')
        values = []
        label_continuations = []
        remainder = label['text'][match.end():]
        if remainder.strip():
            values.append({**label, 'text': remainder.strip(), 'runs': _slice_runs(label['runs'], match.end())})
        for line in sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0])):
            if line is label or not top - 2 <= line['bbox'][1] < end:
                continue
            if abs(line['size'] - label['size']) > body_size * .2:
                if values and line['bbox'][1] > values[-1]['bbox'][3]:
                    break
                continue
            if abs(line['bbox'][0] - body_left) <= 5:
                if values and line['bbox'][1] - values[-1]['bbox'][3] > body_size * 2:
                    break
                values.append(line)
            elif line['bbox'][1] > top + body_size and line['bbox'][0] < body_left - 5:
                if (line['text'].startswith('(') and line['bbox'][2] < body_left - 5
                    and abs(line['bbox'][0] - label['bbox'][0]) < 4
                    and line['bbox'][1] - label['bbox'][3] < body_size * 1.8):
                    label_continuations.append(line)
                    continue
                break
        if not values:
            return []
        label_runs = _slice_runs(label['runs'], 0, len(match.group(1)))
        for continuation in label_continuations:
            label_runs.append({'text': ' ', 'bold': False, 'italic': False})
            label_runs.extend(deepcopy(continuation['runs']))
        rows.append((label, label_runs, values, label_continuations))
    return rows


def _roster_rows(lines, body_size):
    if not any(ROSTER_CUE.search(l['text']) for l in lines):
        return []
    pairs = []
    for row in _baseline_rows(lines):
        if len(row) != 2:
            continue
        left, right = row
        label, value = left['text'].strip(), right['text'].strip()
        if (not 2 <= len(label) <= 50 or len(label.split()) > 7 or label[-1:] in '.?!:;'
            or not any(c.isalpha() for c in label) or not 2 <= len(value) <= 110
            or sum(c.isalpha() for c in value) < len(value) * .6
            or right['bbox'][0] - left['bbox'][2] < body_size * 1.5
            or abs(left['size'] - right['size']) > body_size * .15):
            continue
        pairs.append((left, right))
    positions = collections.Counter((round(a['bbox'][0] / 4), round(b['bbox'][0] / 4)) for a, b in pairs)
    if not positions:
        return []
    (left_x, right_x), count = positions.most_common(1)[0]
    if count < 4:
        return []
    pairs = [(a, b) for a, b in pairs if abs(a['bbox'][0] - left_x * 4) <= 4 and abs(b['bbox'][0] - right_x * 4) <= 4]
    pairs.sort(key=lambda pair: pair[0]['bbox'][1])
    # A single compact run only. A remote matching pair must not capture prose
    # or unrelated paragraphs between it and a roster elsewhere on the page.
    groups = []
    for pair in pairs:
        if not groups or pair[0]['bbox'][1] - groups[-1][-1][0]['bbox'][1] > body_size * 3.2:
            groups.append([pair])
        else:
            groups[-1].append(pair)
    group = max(groups, key=len)
    if len(group) < 4:
        return []
    return [(a, deepcopy(a['runs']), [b], []) for a, b in group]


def _promote_subheads(blocks, lines, width, body_size):
    ordered = sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0]))
    candidates = set()
    for index, line in enumerate(ordered):
        text = line['text'].strip()
        x0, y0, x1, y1 = line['bbox']
        if (not 1.14 * body_size <= line['size'] < 1.5 * body_size
            or not 2 <= len(text.split()) <= 12 or len(text) > 110
            or text[-1:] in '.?!:;' or abs((x0 + x1) / 2 - width / 2) > max(8, width * .025)
            or x1 - x0 > width * .8):
            continue
        above = [l for l in ordered[:index] if l['bbox'][3] <= y0 + .5]
        below = [l for l in ordered[index + 1:] if l['bbox'][1] >= y1 - .5]
        if not above or not below:
            continue
        if y0 - max(l['bbox'][3] for l in above) < body_size * .5 or min(l['bbox'][1] for l in below) - y1 < body_size * .4:
            continue
        candidates.add(text)
    for block in blocks:
        if block['type'] == 'paragraph' and block.get('text', '').strip() in candidates:
            block['type'] = 'heading'
            block['level'] = 2
    return blocks


def refine_structured_blocks(blocks, ordered_lines, page_width, body_size, settings=None, columns=None):
    """Return editable blocks with evidenced label/value grouping and subheads.

    Existing block types are retained: grouped rows are paragraphs whose label is
    bold. Internal `_structured` markers prevent cross-page prose merging; they
    are removed with the engine's other internal fields before serialization.
    """
    if not blocks or not ordered_lines:
        return blocks
    settings = settings or {}
    rows = _date_rows(ordered_lines, body_size) or _roster_rows(ordered_lines, body_size)
    if not rows:
        return _promote_subheads(deepcopy(blocks), ordered_lines, page_width, body_size)
    from .extract import _join_runs, _paragraphs
    page_no = blocks[0]['source_page']
    consumed = {id(line) for label, _, values, annotations in rows for line in [label] + values + annotations}
    # Date lines with an inline event create a synthetic value; the original
    # combined line is consumed through its label identity.
    remaining = [line for line in ordered_lines if id(line) not in consumed]
    assembled = []
    for label, label_runs, values, annotations in rows:
        runs = [{**run, 'bold': True} for run in label_runs]
        runs = _join_runs(runs, [{'text': '— ', 'bold': False, 'italic': False}], False)
        for value in values:
            runs = _join_runs(runs, value['runs'], settings.get('dehyphenate', True))
        bottom = max([label['bbox'][3]] + [value['bbox'][3] for value in values])
        assembled.append({'id': '', 'type': 'paragraph', 'text': ''.join(r['text'] for r in runs), 'runs': runs,
            'source_page': page_no, '_top': label['bbox'][1], '_bottom': bottom,
            '_left': label['bbox'][0], '_size': label['size'], '_structured': True})
    # Rebuild only untouched runs of lines so the roster cannot merge with an
    # introduction or surrounding prose. This retains original emphasis.
    segments = []
    for line in remaining:
        slot = sum(line['bbox'][1] > row['_bottom'] for row in assembled)
        if segments and segments[-1][0] == slot:
            segments[-1][1].append(line)
        else:
            segments.append((slot, [line]))
    result = list(assembled)
    for _, lines in segments:
        result.extend(_paragraphs(lines, page_no, body_size, settings, columns))
    result.sort(key=lambda b: (b.get('_top', 0), b.get('_left', 0)))
    return _promote_subheads(result, ordered_lines, page_width, body_size)
