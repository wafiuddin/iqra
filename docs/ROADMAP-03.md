# Iqra roadmap · Iteration 3

[Previous plan](ROADMAP-02.md) · [Results and decision log](ITERATIONS.md#iteration-2)

## 1. Keep punctuation and emphasis

Compare the exact source lines, saved runs and both formats on synthetic Malay, Indonesian and English text. Preserve repeated words, printed compounds, URLs, numeric ranges and hard hyphens. Join ordinary split words and discretionary hyphens. Respect the existing cleanup option. Require a counterexample for every new rule.

## 2. Handle page turns and structured text

Reuse the same evidence when a paragraph crosses a page or continues inside an index. Require strong geometry and syntax to join year ranges at page edges. Check source spans, italics, short numbers, headings, competing spellings and disabled cleanup. Verify against the sample corpus and scan tests.

## Next decision

Trace the remaining illustrated-book omission found during destination testing. A map chosen for a cover was missing from the body of a book. Measure both saved and packaged copies before changing the cover rule.

Keep the [release checks](ROADMAP-01.md#release-checks) and [AI guide](AI_CONTEXT.md) in use. [Hardware checks](DEVICE_CHECKS.md) remain open until performed on a reader.
