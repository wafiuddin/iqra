import { useEffect, useState } from 'react';
import { AlertCircle, ArrowDownToLine, ArrowRight, BookOpen, Save, ShieldCheck, Tablet, WandSparkles } from 'lucide-react';
import { api } from './api';
import { size } from './fileSize';
import type { Book, ExportQuality } from './types';
import Modal from './Modal';
import ExportCheck from './ExportCheck';
import { FolderSave, FolderSettings } from './EbookFolder';
import './export-dialog.css';

type FileFormat = keyof Book['exports'];
type Sizes = Record<FileFormat, number>;
type Report = { current: Partial<Sizes>; quality: ExportQuality; estimates: Record<ExportQuality, Sizes> };
export type ExportOptions = { format: FileFormat | 'both'; quality: ExportQuality };
type Props = {
  book: Book; dirty: boolean; busy: boolean; kepub: boolean;
  format: ExportOptions['format']; onFormat: (format: ExportOptions['format']) => void;
  onClose: () => void; onExport: (options: ExportOptions) => void;
};

const formats = [
  { value: 'kepub', title: 'KEPUB', hint: 'For devices that support KEPUB' },
  { value: 'epub', title: 'EPUB', hint: 'Widely supported' },
  { value: 'both', title: 'Both', hint: 'One file of each type' },
] as const;
const presets = [
  { value: 'compact', title: 'Compact', hint: 'Smaller files for limited space' },
  { value: 'balanced', title: 'Balanced', hint: 'Preserve detail for everyday reading' },
  { value: 'original', title: 'Original quality', hint: 'Keep images as saved in Iqra' },
] as const;

function useSizes(book: Book, busy: boolean) {
  const path = `/books/${book.id}/export-sizes?updated_at=${encodeURIComponent(book.updated_at)}`;
  const [result, setResult] = useState<{ path: string; sizes?: Report }>();
  useEffect(() => {
    if (busy) return;
    const request = new AbortController();
    api<Report>(path, { signal: request.signal }).then(sizes => {
      if (!request.signal.aborted) setResult({ path, sizes });
    }).catch(() => {
      // Estimates are optional. Keep existing downloads and export available.
      if (!request.signal.aborted) setResult({ path });
    });
    return () => request.abort();
  }, [path, busy]);
  return result?.path === path ? result : undefined;
}

function Download({ format, url, bytes }: { format: FileFormat; url: string; bytes?: number }) {
  const Icon = format === 'epub' ? BookOpen : Tablet;
  const exact = bytes === undefined ? undefined : bytes.toLocaleString() + ' bytes';
  return <a className="download-link" href={url} download title={exact}>
    <Icon size={18} aria-hidden/>
    <span>Download {format.toUpperCase()}
      <small>{format === 'epub' ? '.epub' : '.kepub.epub'}
        {bytes !== undefined && <> · <span aria-hidden>{size(bytes)}</span><span className="visually-hidden">{exact}</span></>}
      </small>
    </span>
    <ArrowDownToLine size={17} aria-hidden/>
  </a>;
}

export default function ExportDialog({ book, dirty, busy, kepub, format, onFormat, onClose, onExport }: Props) {
  const [quality, setQuality] = useState<ExportQuality>(book.settings.export_quality ?? 'balanced');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const result = useSizes(book, busy);
  const report = result?.sizes;
  const estimates = report?.estimates?.[quality];
  const downloads = !dirty && !busy && (book.exports?.epub || book.exports?.kepub);
  const current = presets.find(p => p.value === (report?.quality ?? book.settings.export_quality ?? 'original'));
  const passed = downloads && book.status === 'ready' && !book.error && book.validation?.status === 'passed';
  const title = passed && book.exports.epub && book.exports.kepub ? 'Ready for your e-reader' : 'Export book';

  if (settingsOpen) return <FolderSettings onClose={() => setSettingsOpen(false)}/>;
  return <Modal title={title} onClose={onClose}>
    <div className="export-dialog">
      {book.error && <p role="alert" className="inline-note"><AlertCircle size={16}/>{book.error}</p>}
      {downloads && <section className="saved-downloads" aria-label="Available downloads">
        <div className="download-title">
          <strong>Available downloads</strong>
          {current && <span>{current.title}</span>}
        </div>
        <div className="export-files">
          {book.exports.epub && <Download format="epub" url={book.exports.epub} bytes={report?.current?.epub}/>}
          {book.exports.kepub && <Download format="kepub" url={book.exports.kepub} bytes={report?.current?.kepub}/>}
        </div>
        {passed && <FolderSave key={book.updated_at} book={book} onSettings={() => setSettingsOpen(true)}/>}
        {passed && <div className="validation-note"><ShieldCheck size={16}/>{book.validation.engine} checks passed.</div>}
        {book.validation?.status === 'failed' && <div className="validation-note"><AlertCircle size={16}/>Validation found issues.{book.validation.messages?.length > 0 && ' Review the report below.'}</div>}
        {(!book.validation || book.validation.status === 'not_run') && <div className="validation-note"><AlertCircle size={16}/>Full EPUB validation has not run.</div>}
      </section>}

      <fieldset disabled={busy}>
        <legend>Format</legend>
        <div className="export-choices">
          {formats.map(option => <label key={option.value} className={'export-choice' + (format === option.value ? ' selected' : '')}>
            <input type="radio" name="format" value={option.value} checked={format === option.value}
              disabled={option.value !== 'epub' && !kepub} onChange={() => onFormat(option.value)}/>
            <span><strong>{option.title}</strong><small>{option.hint}</small></span>
          </label>)}
        </div>
        <small className="format-caption" aria-hidden>{formats.find(option => option.value === format)?.hint}</small>
      </fieldset>
      {!kepub && <p className="inline-note">KEPUB conversion is not installed. Standard EPUB is available.</p>}

      <fieldset disabled={busy}>
        <legend className="quality-heading">Export quality
          <span>Estimated size · {format === 'both' ? 'both files' : format.toUpperCase()}</span>
        </legend>
        <div className="quality-options">
          {presets.map(option => {
            const files = report?.estimates?.[option.value];
            return <label key={option.value} className={'export-choice' + (quality === option.value ? ' selected' : '')}>
              <input type="radio" name="quality" value={option.value} checked={quality === option.value}
                onChange={() => setQuality(option.value)}/>
              <span><strong>{option.title}</strong><small>{option.hint}</small></span>
              <b>{files ? size(format === 'both' ? files.epub + files.kepub : files[format]) : '—'}</b>
            </label>;
          })}
        </div>
        <p className="quality-summary" role="status">
          {!result ? 'Estimating file sizes…' : !estimates ? 'Sizes unavailable. You can still export.' :
            (['epub', 'kepub'] as const).filter(file => format === 'both' || file === format)
              .map(file => file.toUpperCase() + ' ≈ ' + size(estimates[file])).join(' · ')}
        </p>
      </fieldset>
      {dirty && <p className="inline-note"><Save size={15}/>Your current edits will be saved before exporting. Estimates use the last saved version.</p>}
      {downloads && current && current.value !== quality && <p className="quality-change">Export again to apply {presets.find(p => p.value === quality)?.title}.</p>}
      <button className="button primary full-width" disabled={busy || (format !== 'epub' && !kepub)}
        onClick={() => onExport({ format, quality })}>
        <WandSparkles size={17}/>Make my ebook{format === 'both' ? 's' : ''}<ArrowRight size={17}/>
      </button>

      {passed && <ExportCheck book={book}/>}
      {downloads && book.validation?.messages?.length > 0 &&
        <details className="validation-details"><summary>View validation report</summary><pre>{book.validation.messages.join('\n')}</pre></details>}
      {book.validation?.status === 'failed' && !book.exports?.epub && !book.exports?.kepub &&
        <div className="validation-details"><strong>Validation report</strong><pre>{book.validation.messages.join('\n')}</pre></div>}
      {downloads && <p className="transfer-note">For USB transfers, copy the file to your <span className="device-name">e-reader</span> and safely eject it. Keep the <code>.kepub.epub</code> extension for KEPUB.</p>}
    </div>
  </Modal>;
}
