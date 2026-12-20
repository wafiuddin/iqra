# Iqra roadmap · Iteration 11

[Previous plan](ROADMAP-10.md) · [Results](ITERATIONS.md#iteration-10)

## Protect article order, OCR decisions and reading links

1. Measure the shared vertical span of two articles. Keep an introductory or closing line outside the columns, and keep a short local heading in its own section. Verify the left-heavy and right-heavy examples, the centered control and every saved and exported passage. Preserve ambiguous interruptions.
2. Test a small additional vote on disputed Arabic lines during manual review. Withhold an incorrect suggestion only when the saved reading has strong support. Protect the four genuine fixes in the 222-line control set and measure the cost.
3. Validate printed contents and footnote links against saved targets. Reject a redirected link even when its destination exists. Test both formats, orphaned notes, shared source labels and intentionally omitted pages.
4. Make short OCR words easier to review. Add optional whole-word Find, preserving exact selections, vowel marks and the original substring search. Test case-sensitive Indonesian examples and multi-script boundaries.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
