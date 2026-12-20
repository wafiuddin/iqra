# Iqra roadmap · Iteration 5

[Previous plan](ROADMAP-04.md) · [Results and decision log](ITERATIONS.md#iteration-4)

## 1. Catch content loss in every new download

The map regression passed structural validation. Verify the actual spine independently against the saved content after each format passes its standards checks. Compare ordered text, headings, notes, labels, captions and image occurrences. Compare image bytes in bounded chunks. Respect custom covers, preserved sheets, spread order and generated headings. Accept legitimate KEPUB position wrappers.

## 2. Explain the result

Expose compact per-format counts in the export dialog. A mismatch should identify the affected part without quoting private text. Withhold the affected format. Keep a checked EPUB available if KEPUB alone fails and preserve existing rollback safeguards. Never mark older unchecked files as matched.

## 3. Test deliberately damaged output

Use original test editions with missing, changed, duplicated and reordered material that can pass structural validation. Run the samples, older projects and browser checks. Record what this check cannot establish, including OCR accuracy and reader-specific behavior.

## Next decision

Follow up on the line review findings from the five-language scans. Two OCR trials can agree on a wrong final letter. Test whether an additional local reading can flag specific errors without changing the text automatically.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
