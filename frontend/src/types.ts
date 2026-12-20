export type ExportQuality = 'compact' | 'balanced' | 'original';
export interface Settings {
  export_quality?: ExportQuality;
  mode: 'auto' | 'reflow' | 'facsimile'; remove_headers: boolean; dehyphenate: boolean; detect_chapters: boolean; include_images: boolean;
  ocr: 'auto' | 'always' | 'off'; ocr_language: string; start_page: number; end_page: number | null; cover_page: number | null;
  page_direction?: 'auto' | 'ltr' | 'rtl';
  paragraph_spacing: 'indented' | 'spaced'; font_family: 'serif' | 'sans-serif'; alignment: 'left' | 'justify'; line_height: number;
}
export interface Metadata { title: string; author: string; language: string; description: string; }
export interface DetectedField { value: string; source: 'pdf_metadata' | 'page_text' | 'ocr' | 'filename' | 'none'; confidence: 'high' | 'medium' | 'low'; page?: number; evidence?: string; role?: 'editor' | 'compiler'; ambiguous_name?: true; }
export interface MetadataSearch { pages_scanned: number; total_pages: number; complete: boolean; stop_reason: 'found' | 'end' | 'budget'; message?: string; }
export interface MetadataDetection { title: DetectedField; author: DetectedField; search?: MetadataSearch; }
export interface MetadataScan { status: 'idle' | 'queued' | 'processing' | 'ready' | 'error'; stage: string; progress: number; pages_scanned: number; total_pages: number; result?: MetadataDetection; error?: string; }
// The legacy google source is read-only: its saved image remains usable offline.
export interface BookCover { source: 'pdf' | 'openlibrary' | 'google' | 'upload' | 'none'; page?: number; cover_id?: number; candidate_id?: string; filename?: string; title?: string; author?: string; source_url?: string; }
export interface CoverCandidate { cover_id?: number; candidate_id?: string; source?: 'openlibrary'; provider?: 'Open Library'; title: string; author: string; year: number | null; source_url: string; thumbnail_url: string; }
export interface Block { id: string; type: 'paragraph' | 'heading' | 'image' | 'quote' | 'list-item' | 'toc-entry' | 'index-entry' | 'footnote'; text: string; source_page: number; source_end_page?: number; level?: number; page_label?: string; target_page?: number; src?: string; alt?: string; image_role?: 'publisher-mark' | 'chapter-mark'; runs?: { text: string; bold?: boolean; italic?: boolean; superscript?: boolean; note_id?: string }[]; }
export interface Chapter { id: string; title: string; source_page: number; blocks: Block[]; }
type CheckedContent = { blocks: number; images: number };
export type Membership = {
  revision: string;
  status: 'auto' | 'want' | 'reading' | 'finished';
  collections: string[];
};
export interface Book {
  shelf?: Membership;
  folder_copy?: { revision: string; files?: Partial<Record<'epub' | 'kepub', string>>; error?: string };
  id: string; batch_id?: string; batch_status?: 'pending' | 'complete' | 'failed' | 'cancelled'; extraction_revision?: string; previous_edition?: { extraction_revision: string; saved_at: string; title: string; pages: number; chapters: number }; sample?: string; page_progression?: 'rtl' | 'ltr' | null; filename: string; status: 'queued' | 'processing' | 'ready' | 'exporting' | 'error'; stage: string; progress: number; created_at: string; updated_at: string; metadata: Metadata; settings: Settings; stats: { pages: number; total_pages?: number; words: number; chapters: number; images: number; ocr_pages: number; preserved_pages: number }; warnings: { code: string; message: string; pages: number[]; severity: 'info' | 'warning' }[]; chapters?: Chapter[]; exports: { epub?: string; kepub?: string }; validation: { status: 'not_run' | 'passed' | 'failed'; engine: string; messages: string[]; content?: { epub?: CheckedContent; kepub?: CheckedContent } }; error?: string; metadata_detection?: MetadataDetection; cover?: BookCover; }
export interface Health { status: string; kepubify: boolean; ocr: boolean; ocr_languages: string[]; ocr_auto_languages?: string[]; epubcheck: boolean; }
export const busyBook = (b: Book | null) => !!b && ['queued', 'processing', 'exporting'].includes(b.status);
export const defaults: Settings = { mode: 'auto', remove_headers: true, dehyphenate: true, detect_chapters: true, include_images: true, ocr: 'auto', ocr_language: 'auto', start_page: 1, end_page: null, cover_page: 1, page_direction: 'auto', paragraph_spacing: 'indented', font_family: 'serif', alignment: 'justify', line_height: 1.55 };
