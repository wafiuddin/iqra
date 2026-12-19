const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const { editInline, changedReferences } = require('../../frontend/src/inlineEdits.ts');
const python = path.resolve(__dirname, '../../.venv/bin/python');

const runs = [
  { text: 'بوکو', bold: true }, { text: '12', superscript: true, note_id: 'note-1-12' },
  { text: ' 🌜 ' }, { text: 'the moon', italic: true }, { text: '2', superscript: true },
  { text: ' star' }, { text: '13', superscript: true, note_id: 'note-1-13' },
];
const joined = block => block.runs.map(run => run.text).join('');
const bookLine = { id: 'line', text: joined({ runs }), runs };

test('inline corrections keep mixed-script runs intact around the edited text', () => {
  const edited = editInline(bookLine, bookLine.text.replace('moon', 'moons'));
  expect(joined(edited)).toBe(edited.text);
  expect(edited.runs[3]).toEqual({ text: 'the moons', italic: true });
  const changed = editInline(edited, edited.text.replace('🌜', '🌛'));
  expect(changed.runs[2]).toEqual({ text: ' 🌛 ' });
  expect(changed.runs.filter(run => run.superscript)).toEqual([runs[1], runs[4], runs[6]]);
  expect(changedReferences(bookLine, changed)).toEqual([]);
  const repeated = { id: 'pair', text: '22', runs: [{ text: '2' }, { ...runs[1], text: '2' }] };
  expect(changedReferences(repeated, editInline(repeated, '2', repeated, 0))).toEqual([]);
  expect(changedReferences(repeated, editInline(repeated, '2', repeated, 1))).toEqual(['2']);
  const year = { id: 'year', text: '202412', runs: [{ text: '2024' }, runs[1]] };
  expect(changedReferences(year, editInline(year, '202512', year, 4))).toEqual([]);
  expect(editInline({ ...bookLine, text: 'stale' }, 'replacement').runs).toBeUndefined();
});

test('partial marker edits and pasted text crossing a reference unlink only the touched note', () => {
  for (const text of [
    ...['1', '2', '14', '123', '312', '1a2', ''].map(value => bookLine.text.replace('12', value)),
    bookLine.text.replace('کو12 🌜 the', 'new'),
  ]) {
    const edited = editInline(bookLine, text, bookLine);
    expect(joined(edited)).toBe(text);
    expect(changedReferences(bookLine, edited)).toEqual(['12']);
    expect(edited.runs.at(-1)).toEqual(runs.at(-1));
    expect(editInline(edited, bookLine.text, bookLine)).toEqual(bookLine);
  }
});

function annotatedPDF() {
  return execFileSync(python, ['-c', `
import sys, pymupdf
pdf = pymupdf.open()
page = pdf.new_page(width=480, height=660)
page.insert_htmlbox((45, 95, 436, 420),
    '<p>Our <b>harbour</b><sup>11</sup> sheltered a quuet <i>boat</i><sup>12</sup> in the rain.</p>'
    '<p>The sailors watched the clouds retreat. A fishing boat followed the light beyond the shore and disappeared under a silver moon.</p>',
    css='p {font-size:14pt; line-height:1.5; margin-bottom:18pt;}')
page.insert_htmlbox((45, 480, 435, 580),
    '<p><b>11</b> The harbour opened in the spring.</p><p><b>12</b> The boat was made of cedar.</p>',
    css='p {font-size:9pt; line-height:1.3;}')
pdf.set_metadata({'title':'The lighthouse', 'author':'Iqra Studio'})
sys.stdout.buffer.write(pdf.tobytes())
`]);
}

function inspectDownload(bytes) {
  return JSON.parse(execFileSync(python, ['-c', `
from io import BytesIO
import json, sys, zipfile
from xml.etree import ElementTree as ET
with zipfile.ZipFile(BytesIO(sys.stdin.buffer.read())) as archive:
    root = ET.fromstring(archive.read('EPUB/chapter-1.xhtml'))
    text = lambda node: ''.join(node.itertext())
    print(json.dumps({
        'prose': text(root.find('.//{*}p')),
        'bold': text(root.find('.//{*}strong')),
        'italics': text(root.find('.//{*}em')),
        'links': sorted(link.get('href') for link in root.findall('.//{*}a')),
        'notes': [text(note) for note in root.findall('.//{*}aside')],
    }))
`], { input: bytes }));
}

test('real PDF corrections preserve both footnote jumps, returns and readable orphan notes in both downloads', async ({ page, request }) => {
  const source = annotatedPDF();
  const upload = await request.post('/api/books', { multipart: {
    file: { name: 'two-notes.pdf', mimeType: 'application/pdf', buffer: source },
    settings: JSON.stringify({ cover_page: null }),
  } });
  expect(upload.status()).toBe(202);
  const { id } = await upload.json();
  const endpoint = '/api/books/' + id;
  const read = async () => (await request.get(endpoint)).json();
  const ready = () => expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
  const edit = page.getByRole('tab', { name: 'Edit chapters' });
  const field = page.getByLabel('Block 1 text', { exact: true });
  const restore = page.getByRole('button', { name: 'Restore block text' });
  const original = 'Our harbour11 sheltered a quuet boat12 in the rain.';
  const corrected = original.replace('quuet', 'quiet');
  const unlinked = corrected.replace('boat12', 'boat');
  try {
    await ready();
    expect((await read()).chapters[0].blocks[0].text).toBe(original);
    await page.goto('/#' + id);
    for (const [text, markers] of [[corrected, ['11', '12']], [unlinked, ['11']]]) {
      await edit.click();
      if (text === unlinked) {
        await field.fill(corrected.replace('boat12', 'boat13'));
        await expect(page.locator('.edit-block').first()).toContainText(/footnote.*12/i);
        await restore.click();
        await expect(field).toHaveValue(corrected);
        await expect(restore).toHaveCount(0);
      }
      await field.fill(text);
      await page.getByRole('button', { name: 'Save', exact: true }).click();
      await expect(page.getByText('Saved locally', { exact: true })).toBeVisible();
      const edited = (await read()).chapters[0].blocks[0];
      expect(edited.text).toBe(text);
      expect(joined(edited)).toBe(text);
      expect(edited.runs.filter(run => run.note_id).map(run => run.text)).toEqual(markers);
      await page.reload();
      await expect(page.locator('.reader-noteref')).toHaveCount(markers.length);
      for (const marker of markers) {
        await page.getByRole('link', { name: 'Read note ' + marker }).click();
        await expect(page.locator('#note-1-' + marker)).toHaveAttribute('aria-current', 'true');
        await page.getByRole('button', { name: 'Back to text' }).click();
      }
      await expect(page.locator('.reader-footnote').last()).toContainText('The boat was made of cedar.');
      const requested = await request.post(endpoint + '/export', { data: { format: 'both' } });
      expect(requested.status()).toBe(202);
      await ready();
      const book = await read();
      expect(book.validation.status).toBe('passed');
      for (const format of ['epub', 'kepub']) {
        const result = inspectDownload(await (await request.get(book.exports[format])).body());
        expect(result.prose).toBe(text);
        expect(result.bold).toBe('harbour');
        expect(result.italics).toBe('boat');
        expect(result.links).toEqual(markers.flatMap(m => ['#note-1-' + m, '#ref-note-1-' + m]).sort());
        expect(result.notes[0]).toContain('The harbour opened in the spring.');
        expect(result.notes[1]).toContain('The boat was made of cedar.');
      }
    }
    expect((await (await request.get(endpoint + '/source')).body()).equals(source)).toBe(true);
  } finally {
    await request.delete(endpoint);
  }
});
