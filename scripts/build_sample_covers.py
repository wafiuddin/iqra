"""Regenerate the library thumbnails from the same PDF pages as the ebooks."""
import argparse
import sys
import tempfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import demo, demo_graphic, demo_rtl


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    samples = [*demo_rtl.SAMPLES, *demo_graphic.SAMPLES]
    parser.add_argument("samples", nargs="*", help=", ".join(samples))
    requested = parser.parse_args().samples or samples
    with tempfile.TemporaryDirectory() as temp:
        for name in requested:
            if name not in samples:
                parser.error(f"Unknown sample {name}")
            pdf = Path(temp) / f"{name}.pdf"
            demo.create_demo_pdf(pdf, name)
            with pymupdf.open(pdf) as document:
                page = document[0]
                scale = 720 / page.rect.height
                cover = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                cover.save(str(ROOT / "frontend/src/brand/samples" / f"{name}.jpg"), jpg_quality=94)


if __name__ == "__main__":
    main()
