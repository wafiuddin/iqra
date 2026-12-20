# Iqra roadmap · Iteration 22

[Previous plan](ROADMAP-21.md) · [Results](ITERATIONS.md#iteration-21)

## Keep your place while comparing downloads

1. After a manual turn or link jump, keep the current reading section when switching EPUB, KEPUB, screen size or text size. Preserve the relative position if the number of screens changes. Account for a synthetic KEPUB title page.
2. Check raster identity after a round trip, section ends, a screen override, a missing target and an ordinary initial source marker. Avoid carrying stale screen numbers between layouts.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
