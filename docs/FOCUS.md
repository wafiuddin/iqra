# Focus mode

In **Reading preview**, select the expand icon beside **Aa** or **Zoom in**. Iqra hides the studio around the open page. The page uses the window height and keeps a comfortable line length on wide screens.

![The Moonlight Post Office in the full-window reader](focus.png)

- Adjust type, spacing, margins and the paper, sepia or night theme as usual.
- Follow a contents link or footnote and use the return control to get back.
- Use the [notebook](NOTEBOOK.md) without leaving the page.
- Turn pages with the arrows, keys or a swipe. Arabic and manga keep their page direction. A split spread stays on the same half when you enter or leave.
- Select the inward arrows to exit. Escape closes the notebook, type panel or image zoom first. Press Escape again to return to the studio.

The reader keeps a position in the text as the window changes size. A passage can move to a different screen number. Entering focus mode does not save edits or change the exported layout.

[Browser checks](../tests/browser/focus-reading.spec.cjs) cover an exact passage spanning italic and bold text, desktop and phone layouts, enlarged text at night, the footer, a right-to-left spread and the notebook.
