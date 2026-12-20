"""Prepare a smaller JPEG for an ebook without changing the saved page."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops

MIN_BYTES = 32 * 1024


def _close_enough(source, result, compact):
    # Keep faint lettering and local details in view. A single average across
    # a white page would barely register a change to a caption in one corner.
    if result.size != source.size:
        return False
    delta = ImageChops.difference(source, result)
    grid = (source.width // 80, source.height // 80)
    if source.mode == "RGB":
        regions = delta.resize((3, 4), Image.Resampling.BOX)
        if max(high for _, high in regions.getextrema()) > (4 if compact else 3):
            return False
        local = delta.resize(grid, Image.Resampling.BOX)
        if max(high for _, high in local.getextrema()) > (10 if compact else 7):
            return False
        delta = ImageChops.difference(source.convert("L"), result.convert("L"))
    if delta.getextrema()[1] > (56 if compact else 40):
        return False
    return delta.resize(grid, Image.Resampling.BOX).getextrema()[1] <= (6 if compact else 4)


def _encode(source, size, compact):
    stream = BytesIO()
    # Full chroma resolution protects small colored lettering and sharp lines.
    source.save(stream, "JPEG", quality=74 if compact else 86, subsampling=0, optimize=True)
    if stream.tell() > size * .95:
        return None
    with Image.open(stream) as result:
        if _close_enough(source, result, compact):
            return stream.getvalue()
    return None


def optimized_image(path: Path, quality: str) -> bytes | None:
    """Return a checked alternative, or None to keep the exact original asset."""
    if quality not in {"balanced", "compact"} or path.suffix.lower() not in {".jpg", ".jpeg"}:
        return None
    try:
        size = path.stat().st_size
        if size < MIN_BYTES:
            return None
        with Image.open(path) as image:
            if (image.format != "JPEG" or image.mode not in {"RGB", "L"}
                    or min(image.size) < 192 or image.width * image.height > 6_000_000
                    or "icc_profile" in image.info or "exif" in image.info):
                return None
            # The usual quality-90 luminance table sums to 736. Coarser
            # quantization suggests an already compressed scan or illustration.
            table = image.quantization.get(0)
            if not table or sum(table) > 736:
                return None
            gray = image.convert("L")
            lo, hi = gray.getextrema()
            if hi - lo < 80:
                return None
            # Sparse print on paper (or reversed out of black) needs an
            # extra guard. Dots and hairlines occupy too few pixels to
            # affect even a local mean. Keep the saved JPEG in Balanced.
            if quality == "balanced":
                histogram = gray.histogram()
                background = max(sum(histogram[230:]), sum(histogram[:26]))
                if background >= image.width * image.height * .90:
                    return None
            neutral = image.mode == "L" or ImageChops.difference(image, gray.convert("RGB")).getbbox() is None
            source = gray if neutral else image
            if quality == "compact":
                candidate = _encode(source, size, True)
                if candidate is not None:
                    return candidate
            return _encode(source, size, False)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        # A decoder or encoder limitation must never drop the original asset.
        return None
