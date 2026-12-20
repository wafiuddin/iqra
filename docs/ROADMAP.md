# Iqra roadmap · Iteration 39

[Previous plan](ROADMAP-38.md) · [Results](ITERATIONS.md#iteration-38)

## Recognize a note-heavy page

In a short selection, footnotes may occupy more text than the main paragraphs. A test document with two raised references and a small-print date exposed a missed link when the body-size estimate fell to the size of the notes.

Look for an independent local type-size signal only when ordinary matching fails. Require corroborating native superscripts, body text, an aligned rule and a small detached band. Keep conventional pages, tables, scans, captions and exponents unchanged. Check paragraph roles as well as published links and adjacent pages.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
