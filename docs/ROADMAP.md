# Iqra roadmap · Iteration 19

[Previous plan](ROADMAP-18.md) · [Results](ITERATIONS.md#iteration-18)

## Preserve the emphasis of each occurrence

1. Compare saved bold, italic and superscript spans with the text in both downloads. Detect a style transferred to the wrong repeated word, lost around punctuation or split by a KEPUB position span. Preserve valid nested styles, notes, Unicode and edited text.
2. Verify an actual printed PDF containing two identical words and an italic passage across several sentences. Compare the reader and both saved formats. Keep heading and quote semantics separate for the next check.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
