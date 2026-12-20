# Iqra roadmap · Iteration 9

[Previous plan](ROADMAP-08.md) · [Results and decision log](ITERATIONS.md#iteration-8)

## 1. Reproduce silent reading-order failures

A PDF with columns beginning near 40 and 267 points on a 612-point sheet passed word coverage but interleaved the two accounts row by row. Measure both left-heavy and right-heavy layouts against known reading order. Include a centered control, shuffled drawing order, emphasis and a full-width title.

## 2. Use the actual space between columns

Find a stable gutter from repeated line spans and aligned left edges. Require enough continuous prose and vertical overlap on both sides. Preserve current decisions on indexes, contents, notes, tables, scans, mixed direction and headings. Do not infer column order from two aligned labels. When a substantial heading interrupts both columns, prefer the source sheet if reading order is unclear.

## 3. Release checks and next plan

Check the paginated reader against the original and both exported files. Run the full regression suite, all scan matrices, all examples, the browser suite, production build and palette checks. Refresh the synthetic hardware kit and leave the physical checks open without a connected reader. Record any unresolved failures, timing conditions and the next priorities.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
