# Iqra roadmap · Iteration 8

[Previous plan](ROADMAP-07.md) · [Results and decision log](ITERATIONS.md#iteration-7)

## 1. Recover upright native text

A printed sheet can look upright because the PDF rotates its already rotated text. Six paragraphs came out backwards at a half turn. Quarter turns lost reflow. Recover displayed coordinates only with consistent horizontal prose and safe geometry. Never alter the source file or its crop. Keep normal pages, ordinary rotation metadata and the existing Arabic, Jawi and scan paths intact.

## 2. Protect ambiguous pages

A link, mixed direction, table, annotation, form or artwork may use a different coordinate space. In automatic mode, preserve uncertain sheets with the appropriate notes. Respect manual overrides. Verify emphasis, word order, cropped pages, assets, links and both downloads. Compare a cropped half turn in the browser with the PDF.

## Next decision

The same reading-order study identified two columns of unequal width that interleave silently. Inspect the boundaries between long prose, sidebars, headings and tables before extending column detection.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
