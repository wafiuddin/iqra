"""A smaller embedded face must preserve shaping, labels and the font license."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fontTools import subset
from fontTools.ttLib import TTFont
import pymupdf
import pytest

from backend import epub, fidelity, storage
from backend.demo_rtl import SAMPLES
from backend.font_subset import subset_naskh
from test_inline_naskh import FONT, inline_book


SOURCE = Path(__file__).parents[1] / "frontend/public" / FONT
MIXED = "سَلَامٌ الله مِثَالٌ ا\u0654مل زَيْد ز\u200dيْد ز\u200cيْد ڤتڠ ڽ ݢ ١۲ لا · PDF 2026"


@pytest.mark.parametrize("story", SAMPLES.values(), ids=SAMPLES)
def test_subset_retains_covered_characters_and_layout_rules(story):
    lines = [story.title, MIXED]
    for heading, paragraphs in story.chapters:
        lines.extend([heading, *paragraphs])
    data = subset_naskh(SOURCE, iter(lines))
    assert len(data) < SOURCE.stat().st_size // 2
    assert data == subset_naskh(SOURCE, reversed(lines))
    with TTFont(SOURCE) as full, TTFont(BytesIO(data)) as font:
        # A shaper can compose the decomposed hamza in MIXED.
        expected = set(map(ord, "".join(lines) + "أ")).intersection(full.getBestCmap())
        assert expected.issubset(font.getBestCmap())
        for name in (0, 13, 14):
            assert font["name"].getDebugName(name) == full["name"].getDebugName(name)
        features = {feature.FeatureTag for table in ("GSUB", "GPOS")
                    for feature in font[table].table.FeatureList.FeatureRecord}
        assert {"init", "medi", "fina", "rlig", "mark", "mkmk"} <= features


@pytest.mark.parametrize("failure", ["error", "missing glyph"])
def test_unusable_subset_falls_back_to_original_font(monkeypatch, failure):
    def unusable(self, font):
        if failure == "error":
            raise ValueError("Unsupported font")
        # Simulate a successful save that silently dropped the text.
        replacement = subset.Subsetter()
        replacement.populate(text=" ")
        original_subset(replacement, font)
    original_subset = subset.Subsetter.subset
    monkeypatch.setattr(subset.Subsetter, "subset", unusable)
    assert subset_naskh(SOURCE, [MIXED]) == SOURCE.read_bytes()


def test_subset_uses_current_text_and_labels_and_ignores_stale_runs():
    book = inline_book()
    chapter, = book["chapters"]
    chapter["title"] = "ڽ"
    chapter["blocks"] = [dict(type="toc-entry", text="ڤ", page_label="٢", runs=[dict(text="ݢ")])]
    data = epub.font_bytes(book, SOURCE, "balanced")
    with TTFont(BytesIO(data)) as font:
        assert set(map(ord, "ڽڤ٢")).issubset(font.getBestCmap())
        assert ord("ݢ") not in font.getBestCmap()


def _screens(path):
    with pymupdf.open(path) as reader:
        for width, height in ((320, 600), (758, 1024)):
            reader.layout(width=width, height=height, fontsize=18)
            for page in reader:
                yield page.get_text(), page.get_pixmap(colorspace=pymupdf.csGRAY).digest


def test_mixed_script_screens_match_full_font_in_both_formats(tmp_path):
    book = inline_book()
    chapter, = book["chapters"]
    chapter["blocks"].append(dict(id="marks", type="paragraph", text=MIXED, source_page=4))
    originals = {}
    for quality in ("original", "balanced", "compact"):
        book["settings"]["export_quality"] = quality
        path = epub.build_epub(book, tmp_path, tmp_path / f"{quality}.epub")
        files = {"epub": path}
        if storage.tool_path("kepubify"):
            files["kepub"] = epub.build_kepub(path, tmp_path / f"{quality}.kepub.epub")
        for output, file in files.items():
            fidelity.verify(book, tmp_path, file)
            with ZipFile(file) as archive:
                data = archive.read("EPUB/" + FONT)
                assert b"SIL OPEN FONT LICENSE" in archive.read("EPUB/styles.css")
            if quality == "original":
                assert data == SOURCE.read_bytes()
                originals[output] = list(_screens(file))
            else:
                assert len(data) < SOURCE.stat().st_size // 2
                assert list(_screens(file)) == originals[output]
