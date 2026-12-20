# Iqra roadmap · Iteration 13

[Previous plan](ROADMAP-12.md) · [Results](ITERATIONS.md#iteration-12)

## Read Arabic and Jawi in a Latin-language book

1. Reproduce punctuation that lands before the sentence when an English, Malay or Indonesian book contains Arabic or Jawi paragraphs. Keep page turns and publication language. Set paragraph direction from the first strong character, include Naskh where needed, and compare glyph positions and links in both downloads. Verify actual Latin-only controls.
2. Recover the six separated Latin and Arabic-script paragraphs that currently become a single image. Preserve uncertain inline order, ambiguous mappings, columns, parallel baselines and forced modes. Check exact text, paragraph order and the original PDF.
3. Mirror local direction and font choices in the reader without reversing the page controls. Cover the running head, generated headings, text blocks and captions. Check text size, Find and keyboard navigation at phone width.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
