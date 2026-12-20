# Iqra roadmap · Iteration 26

[Previous plan](ROADMAP-25.md) · [Results](ITERATIONS.md#iteration-25)

## Protect illustrated pages from layout changes

1. Check the fixed-layout package, spread setting and every sheet viewport against the corresponding artwork. Include an uneven split, RTL page order, a selected interior cover, rotated or landscape sheets and repeated artwork.
2. Verify unchanged EPUB and KEPUB, reject altered layout instructions, retain ordinary prose and keep image inspection bounded. Recheck split navigation and both reading directions.

Run the [release checks](VALIDATION.md#run-the-checks) against the original examples. Record the results, limitations and next decision in the [development log](ITERATIONS.md). Keep [physical checks](DEVICE_CHECKS.md) open until tested on hardware.
