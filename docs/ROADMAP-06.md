# Iqra roadmap · Iteration 6

[Previous plan](ROADMAP-05.md) · [Results and decision log](ITERATIONS.md#iteration-5)

## 1. Check an Arabic line when two readings agree

The independent Arabic scan has a missing final hamza despite two high-confidence readings. Reproduce it across additional text and scales. Use a bounded third local trial only for eligible lines during **Check OCR lines**. Treat a differing result as a suggestion. Preserve every character in the book and downloads until explicit review and save. Check names, numbers, marks, unrelated words, clean Arabic and Jawi.

## 2. Point out the difference

Make it easy to see which words differ between the saved line and the proposal. Keep Arabic letter joining and combining marks intact. Test the new passage in the browser at phone width. Check a one-character edit, cancellation, save, re-export and an unchanged neighboring line.

## Next decision

Line review can identify one discrepancy. Explore how a reader can locate other occurrences in a long draft, including an Arabic phrase queried without vowel marks.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
