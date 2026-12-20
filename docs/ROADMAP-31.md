# Iqra roadmap · Iteration 31

[Previous plan](ROADMAP-30.md) · [Results](ITERATIONS.md#iteration-30)

## Review uncertain names and page changes with less guesswork

### 1. Show the evidence for an ambiguous name

In a PDF without a language tag, *Oleh Koval* can identify the person or introduce a one-word name. Iqra currently suggests *Koval*. In Book details, offer the preserved line and the interpreted name together with the PDF page and confidence. Retain a manual credit unless the reader explicitly picks an alternative.

Test untagged, Malay, Indonesian, English and Ukrainian pages. Keep explicit author, editor and compiler credits intact. Confirm the chosen value in the library and both downloads after saving. Keep OCR and native-text examples separate.

### 2. Make reflow changes easier to compare

When one saved paragraph becomes two, the review currently marks the complete middle range. Identify unique matching passages inside that range and show the number of changed passages on each side. Let the reader jump to the next difference without losing the PDF page or the existing group selection.

Start with a split paragraph, a reordered pair, a changed image description and a bilingual quotation. Check a 320 px viewport and keyboard focus. Keep partial replacement disabled for changed structure, repeated text, uncertain boundaries and notes. Verify undo against the earlier bytes.

### 3. Compare hardware and simulation

Use the existing worksheet on an available e-reader. Prioritize punctuation in Arabic and Jawi, enlarged text, note returns, spread halves and the optional KEPUB title sheet. Record device model, firmware, format and reproducible steps. Treat untested entries as open. Convert any confirmed mismatch into a small synthetic case for the next cycle.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
