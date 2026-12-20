# Choose a size for your e-reader

Open **Export book**. Choose EPUB, KEPUB or both, then compare the estimates under **Export quality**. The label above the download buttons tells you which version is ready now. Selecting another option leaves those files available until you make the new edition.

| Choice | When to use it | What Iqra does |
| --- | --- | --- |
| **Balanced** | Start here for everyday reading. | Keeps the cover and sparse print as saved. Tries smaller JPEGs for detailed pages and trims unused Arabic and Jawi font data. |
| **Compact** | Try this for a shelf of comics or limited device space. | Tries stronger JPEG compression, including covers generated from the PDF. Small lettering and fine textures may look softer. |
| **Original quality** | Choose this for maps, detailed diagrams or delicate scans. | Keeps the exact saved image bytes and the full embedded font when one is needed. |

Select **Make my ebook** or **Make my ebooks** to apply the choice to this book. Iqra saves pending edits before export. The PDF and saved illustrations stay available, so you can switch back to Original quality without rebuilding or running OCR again. The **Download KEPUB** shortcut retrieves the existing file.

![The Jawi example has two Balanced downloads and shows an estimated 182 KiB Compact EPUB](export-quality.png)

## Read the sizes

- **Available downloads** shows measured sizes. Hover over a file to see its byte count. With **Both** selected, the estimates show the combined space and a separate figure for each format.
- Estimates use the last saved book. Iqra measures its text and fonts and samples up to five eligible illustrations across the size range. It considers the PDF cover separately. A long book with mixed artwork may differ from its estimate. KEPUB adds reading positions and can add a title page.
- If estimates are unavailable you can still export. Open the dialog again to check measured sizes. One KiB is 1,024 bytes and one MiB is 1,024 KiB.

## What the samples show

These are complete EPUB downloads, rounded to the nearest KiB. The examples are short, so a cover or font can account for much of the book. The [validation record](VALIDATION.md#iteration-45-checks) also covers KEPUB.

| Built-in example | Original quality | Balanced | Compact |
| --- | ---: | ---: | ---: |
| Comic | 2,049 KiB | 1,605 KiB | 1,105 KiB |
| Manga | 1,410 KiB | 1,106 KiB | 809 KiB |
| Arabic | 425 KiB | 328 KiB | 192 KiB |
| Jawi | 423 KiB | 321 KiB | 182 KiB |
| The Moonlight Post Office | 260 KiB | 260 KiB | 162 KiB |

For a text-only book with a cover, Balanced and Original quality can be the same size. Preserved pages are images and can take more space than the PDF. Original quality starts with the images saved during conversion. Preserved pages have a maximum long edge of 1,800 pixels. Changing the preset keeps those dimensions.

## What stays intact

Iqra checks proposed JPEGs against the saved image, including differences in small areas. It keeps the saved image when the candidate fails a check or saves less than 5%. Custom covers, table images and split halves stay intact. Repeated artwork can share one file while retaining each page, caption and description.

[File preview](FILE_PREVIEW.md) shows the exported edition. Inspect the smallest lettering and compare with the PDF, especially after choosing Compact. [Export checks](EXPORT_CHECKS.md) verify the book against the saved edition. A physical display can show fine details differently.
