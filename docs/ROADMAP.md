# Iqra roadmap · Iteration 12

[Previous plan](ROADMAP-11.md) · [Results](ITERATIONS.md#iteration-11)

## Match precise source destinations and read three columns

1. Reproduce the printed contents jump within and across chapters when a paragraph crosses onto the intended page. Prefer its first directly assigned block, while keeping the continuation fallback if no block starts there. Check the return path at both widths.
2. Reject a displaced source marker and altered page list in either download. Check labels, first-block ownership and equivalent destinations for continuations, fixed pages and covers. Keep verification independent of the writer.
3. Test uneven three-column articles with shuffled drawing order. Read each verified column in turn and preserve the original image if a third column makes an earlier two-column guess unsafe. Check saved text, emphasis, preview and both files.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
