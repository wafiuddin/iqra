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
YEAR = r"(?:1[5-9]|20)\d{2}"
DATED_EVENT = re.compile(r"^(?P<label>" + YEAR + r"(?:\s*\([^()\n]{1,30}\))?"
    r"(?:\s*[–—-]\s*(?:" + YEAR + r"|\d{2})(?:\s*\([^()\n]{1,30}\))?)?)\s+[–—-]\s+\S")
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DIARY_DATE = re.compile(r"^(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?"
    r"(?:" + MONTH + r"\s+\d{1,2}|\d{1,2}\s+" + MONTH + r")[,]?\s+\[?" + YEAR + r"\]?(?:$|\s*[–—-]\s+)", re.I)
NUMBERED_REPORT = re.compile(r"^(?:(?:report|entry|dispatch)\s+(?:no\.?\s*)?\d+[a-z]?(?:\s*[—:.-]\s*.+)?|\d{1,3}[.)]\s+(?:report|entry|dispatch)\b.{0,80})$", re.I)
REFERENCE_NUMBER = re.compile(r"^\d{1,3}[a-z]?[.)](?:\s+|$)", re.I)
REFERENCE_CUE = re.compile(r"\b" + YEAR + r"\b|https?://|\bdoi\s*:", re.I)


def _emphasize_prefix(runs, length):
    """Bold a printed label without changing its spacing or punctuation."""
    result = []
    offset = 0
    for run in runs:
        cut = max(0, min(len(run['text']), length - offset))
        if cut:
            result.append({**run, 'text': run['text'][:cut], 'bold': True})
        if cut < len(run['text']):
            result.append({**run, 'text': run['text'][cut:]})
        offset += len(run['text'])
    return result


def _inline_chronology(blocks, lines, body_size):
    starts = [(line, DATED_EVENT.match(line['text'])) for line in lines if DATED_EVENT.match(line['text'])]
    if len(starts) < 2:
        return blocks
    left_key, count = collections.Counter(round(line['bbox'][0] / 3) for line, _ in starts).most_common(1)[0]
    if count < 2:
        return blocks
    starts = [(line, match) for line, match in starts if abs(line['bbox'][0] - left_key * 3) <= 3]
    left = min(line['bbox'][0] for line, _ in starts)
    continuations = [line for line in lines if left + body_size * .75 < line['bbox'][0] < left + body_size * 4
        and abs(line['size'] - starts[0][0]['size']) < body_size * .2 and not DATED_EVENT.match(line['text'])]
    if len(continuations) < 2:
        return blocks
    indent_key, count = collections.Counter(round(line['bbox'][0] / 3) for line in continuations).most_common(1)[0]
    if count < 2:
        return blocks
    aligned = [line['bbox'][0] for line in continuations if abs(line['bbox'][0] - indent_key * 3) <= 3]
    indent = sum(aligned) / len(aligned)
    for block in blocks:
        if block['type'] != 'paragraph':
            continue
        for line, match in starts:
            if abs(block.get('_top', -999) - line['bbox'][1]) <= 1 and block['text'].startswith(line['text']):
                block['runs'] = _emphasize_prefix(block.get('runs', [{'text': block['text']}]), match.end('label'))
                block['_structured'] = True
                block['_chronology_row'] = True
                block['_continuation_left'] = indent
                break
    return blocks


def _reference_groups(lines, body_size):
    """Repeated citation starts and hanging continuations, not arbitrary prose."""
    ordered = [line for row in _baseline_rows(lines) for line in row]
    body = [line for line in ordered if body_size * .85 <= line['size'] <= body_size * 1.12]
    if len(body) < 6:
        return []
    left = min(line['bbox'][0] for line in body)
    groups = []
    for line in body:
        x0, y0, _, _ = line['bbox']
        if abs(x0 - left) <= 3:
            groups.append([line])
        elif (groups and body_size * .75 < x0 - left < body_size * 6
              and (abs(y0 - groups[-1][-1]['bbox'][1]) <= body_size * .2
                   or -.5 * body_size <= y0 - groups[-1][-1]['bbox'][3] < body_size * 1.2)
              and abs(line['size'] - groups[-1][0]['size']) < body_size * .2):
            groups[-1].append(line)
    numbered = [group for group in groups if REFERENCE_NUMBER.match(group[0]['text']) and len(group) > 1]
    if len(numbered) >= 3:
        return numbered
    citations = [group for group in groups if not DATE.match(group[0]['text'])
        and REFERENCE_CUE.search(' '.join(line['text'] for line in group))]
    if (len(citations) < 3 or sum(len(group) > 1 for group in citations) < 2
        or sum(len(group) for group in citations) < len(body) * .6):
        return []
    first, last = groups.index(citations[0]), groups.index(citations[-1])
    return [group for index, group in enumerate(groups) if group in citations
        or len(group) > 1 and (first <= index <= last or REFERENCE_NUMBER.match(group[0]['text']))]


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


def _promote_subheads(blocks, lines, width, body_size, settings=None, columns=None):
    from .extract import _join_runs, _paragraphs
    ordered = sorted(lines, key=lambda line: (line['bbox'][1], line['bbox'][0]))
    body = [line for line in ordered if body_size * .85 <= line['size'] <= body_size * 1.15]
    body_left = min((line['bbox'][0] for line in body), default=0)
    body_right = max((line['bbox'][2] for line in body), default=0)
    candidates = {}
    for index, line in enumerate(ordered):
        text = line['text'].strip()
        x0, y0, x1, y1 = line['bbox']
        if (not 1 <= len(text.split()) <= 20 or len(text) > 160 or text[-1:] in '.?!:;'
            or x1 - x0 > width * .85):
            continue
        above = [item for item in ordered[:index] if item['bbox'][3] <= y0 + .5]
        below = [item for item in ordered[index + 1:] if item['bbox'][1] >= y1 - .5]
        if not below:
            continue
        gap_above = y0 - max((item['bbox'][3] for item in above), default=-999)
        gap_below = min(item['bbox'][1] for item in below) - y1
        # Tall Arabic marks can enlarge a scan's ink box. A full line at
        # the regular right margin is weak evidence of a centered heading.
        rtl_body = line.get('_logical') and len(body) >= 2 and abs(x1 - body_right) < body_size * .35
        centered = (1.14 * body_size <= line['size'] < 1.5 * body_size
            and not rtl_body and len(text.split()) >= 2 and len(text) <= 110
            and abs((x0 + x1) / 2 - width / 2) <= max(8, width * .025)
            and above and gap_above >= body_size * .5 and gap_below >= body_size * .4)
        emphasis = sum(len(run['text']) for run in line['runs'] if run.get('italic') or run.get('bold')) / max(1, len(text))
        dated = bool(DIARY_DATE.match(text))
        report = bool(NUMBERED_REPORT.match(text))
        adjacent_date_above = bool(index and DIARY_DATE.match(ordered[index - 1]['text'])
            and gap_above <= body_size * .5)
        adjacent_date_below = bool(index + 1 < len(ordered) and DIARY_DATE.match(ordered[index + 1]['text'])
            and gap_below <= body_size * .5)
        isolated_emphasis = (emphasis >= .9 and .9 * body_size <= line['size'] < 1.5 * body_size
            and abs(x0 - body_left) <= 4 and not columns
            and (above or dated or report or line['size'] >= body_size * 1.02)
            and (gap_above >= body_size * .65 or dated and adjacent_date_above)
            and (gap_below >= body_size * .2 or dated and adjacent_date_below))
        if centered or isolated_emphasis:
            candidates[id(line)] = dated
    if not candidates:
        return blocks
    result = []
    for block in blocks:
        if block['type'] != 'paragraph' or block.get('_structured'):
            result.append(block)
            continue
        compact = re.sub(r'\s+', '', block.get('text', ''))
        relevant = [line for line in ordered if line['bbox'][1] >= block.get('_top', 0) - .5
            and line['bbox'][3] <= block.get('_bottom', 0) + .5
            and re.sub(r'\s+', '', line['text']).rstrip('-') in compact]
        if not any(id(line) in candidates for line in relevant):
            result.append(block)
            continue
        pending = []
        for line in relevant:
            if id(line) not in candidates:
                pending.append(line)
                continue
            if pending:
                result.extend(_paragraphs(pending, block['source_page'], body_size, settings or {}, columns))
                pending = []
            if (result and result[-1].get('_diary_date') and candidates[id(line)]
                and line['bbox'][1] - result[-1]['_bottom'] < body_size * .5):
                result[-1]['runs'] = _join_runs(result[-1]['runs'], line['runs'], False)
                result[-1]['text'] = ''.join(run['text'] for run in result[-1]['runs'])
                result[-1]['_bottom'] = line['bbox'][3]
            else:
                result.append({'id': '', 'type': 'heading', 'level': 2, 'text': line['text'],
                    'runs': deepcopy(line['runs']), 'source_page': block['source_page'],
                    '_top': line['bbox'][1], '_bottom': line['bbox'][3], '_left': line['bbox'][0],
                    '_size': line['size'], '_diary_date': candidates[id(line)]})
        if pending:
            result.extend(_paragraphs(pending, block['source_page'], body_size, settings or {}, columns))
    return result


def _reference_blocks(blocks, lines, groups, body_size, settings, columns):
    from .extract import _join_runs, _paragraphs
    page_no = blocks[0]['source_page']
    starts = {id(group[0]): group for group in groups}
    consumed = {id(line) for group in groups for line in group}
    result, pending = [], []
    for line in [item for row in _baseline_rows(lines) for item in row]:
        if id(line) in starts:
            if pending:
                result.extend(_paragraphs(pending, page_no, body_size, settings, columns))
                pending = []
            group = starts[id(line)]
            runs = []
            for item in group:
                runs = _join_runs(runs, item['runs'], settings.get('dehyphenate', True))
            result.append({'id': '', 'type': 'paragraph', 'text': ''.join(run['text'] for run in runs),
                'runs': runs, 'source_page': page_no, '_top': group[0]['bbox'][1],
                '_bottom': group[-1]['bbox'][3], '_left': group[0]['bbox'][0],
                '_size': group[0]['size'], '_structured': True, '_reference_row': True})
        elif id(line) not in consumed:
            pending.append(line)
    if pending:
        result.extend(_paragraphs(pending, page_no, body_size, settings, columns))
    return result


def refine_structured_blocks(blocks, ordered_lines, page_width, body_size, settings=None, columns=None):
    """Return editable blocks with evidenced label/value grouping and subheads.

    Existing block types are retained: grouped rows are paragraphs whose label is
    bold. Internal `_structured` markers prevent cross-page prose merging; they
    are removed with the engine's other internal fields before serialization.
    """
    if not blocks or not ordered_lines:
        return blocks
    settings = settings or {}
    blocks = _inline_chronology(deepcopy(blocks), ordered_lines, body_size)
    if any(block.get('_chronology_row') for block in blocks):
        return _promote_subheads(blocks, ordered_lines, page_width, body_size, settings, columns)
    references = _reference_groups(ordered_lines, body_size) if not columns else []
    if references:
        result = _reference_blocks(blocks, ordered_lines, references, body_size, settings, columns)
        return _promote_subheads(result, ordered_lines, page_width, body_size, settings, columns)
    rows = _date_rows(ordered_lines, body_size) or _roster_rows(ordered_lines, body_size)
    if not rows:
        return _promote_subheads(deepcopy(blocks), ordered_lines, page_width, body_size, settings, columns)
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
    return _promote_subheads(result, ordered_lines, page_width, body_size, settings, columns)
