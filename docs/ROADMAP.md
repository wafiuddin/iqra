# Iqra roadmap · Iteration 33

[Previous plan](ROADMAP-32.md) · [Results](ITERATIONS.md#iteration-32)

## Correct repeated words in context

A word found by OCR line review may occur throughout the book. Let a reader preview the exact printed occurrences, choose which ones to change together and undo before leaving the review. Apply the changes to the current draft. Preserve earlier unsaved edits.

Separate broad search from replacement. Keep case, marks, Arabic and Jawi letters, compounds, ligatures, styled boundaries and superscripts distinct. Restrict the selection to visible results in one batch. Exercise long result lists, a 320 px phone and original PDF bytes. Verify the saved correction and emphasis in both downloaded formats.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
