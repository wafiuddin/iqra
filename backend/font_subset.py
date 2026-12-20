"""Trim the bundled Naskh font for one ebook, without writing a shared font file."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Iterable
from unicodedata import normalize


def subset_naskh(source: Path, texts: Iterable[str]) -> bytes:
    """Keep the original font if we cannot prove the subset covers the book."""
    original = source.read_bytes()
    try:
        from fontTools import subset
        from fontTools.ttLib import TTFont

        # A shaper may compose or decompose hamzas and vowel marks. Include
        # both spellings without changing the actual text in the publication.
        # Also allow reader-generated spacing, kashidas and joining controls.
        chars = set(" 0123456789.,:!\u00a0\u0640\u200b\u200c\u200d\u200e\u200f\u25cc")
        for text in texts:
            chars.update(text)
            chars.update(normalize("NFC", text))
        chars.update(normalize("NFD", "".join(chars)))
        with TTFont(BytesIO(original), recalcTimestamp=False) as font:
            # Latin body text is usually supplied by the device's own face.
            required = set(map(ord, chars)).intersection(font.getBestCmap())
            # Follow substitution and positioning rules for contextual forms,
            # ligatures and mark stacking. Keep the full license and credits.
            options = subset.Options(layout_features=["*"], name_IDs=["*"], notdef_outline=True)
            builder = subset.Subsetter(options=options)
            builder.populate(unicodes=required)
            builder.subset(font)
            data = BytesIO()
            font.save(data)
        if data.tell() < len(original):
            with TTFont(data) as result:
                if required.issubset(result.getBestCmap()):
                    return data.getvalue()
    except Exception:
        # A missing dependency or an unsupported font table must never
        # prevent an existing offline installation from exporting a book.
        pass
    return original
