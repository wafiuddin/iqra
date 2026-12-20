# Iqra roadmap · Iteration 34

[Previous plan](ROADMAP-33.md) · [Results](ITERATIONS.md#iteration-33)

## Read a short Arabic or Jawi phrase inside a Latin sentence

Verify a Latin-first paragraph that contains Arabic or Jawi, with no separate right-to-left block. Check which font is actually drawn on screen, and which font can be used offline in each export. A local system font can conceal a missing book font.

Preserve Latin type and punctuation, emphasis, page direction, reference markers and exact Unicode text. Test both reader typefaces and both exported formats. Keep the ordinary Latin, full Arabic and Jawi examples in the comparison.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
