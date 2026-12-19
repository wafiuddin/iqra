"""Line OCR in the isolated tools environment. One process per conversion."""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path
from statistics import median

from PIL import Image, ImageOps


def bands(mask):
    """Find horizontal ink bands, bridging the small gaps above and below dots."""
    rows = mask.resize((1, mask.height), Image.Resampling.BOX).getdata()
    start = last = None
    for y, ink in enumerate(rows):
        if not ink:
            continue
        if last is not None and y - last > 6:
            yield start, last + 1
            start = None
        if start is None:
            start = y
        last = y
    if start is not None:
        yield start, last + 1


def jawi_reader(path):
    import torch
    from bidi.algorithm import get_display
    from kraken.lib import models
    from kraken.lib.dataset import ImageInputTransforms

    torch.set_num_threads(2)
    model = models.load_any(str(path))
    batch, channels, height, width = model.nn.input
    transform = ImageInputTransforms(batch, height, width, channels, (16, 0), valid_norm=False)

    def recognize(image):
        # Kraken reads the pixels from left to right. Restore Unicode logical
        # order, including embedded numbers, before storing any text.
        predictions = model.predict(transform(image).unsqueeze(0))[0]
        text = get_display(''.join(char for char, *_ in predictions), base_dir='R')
        confidence = sum(item[-1] for item in predictions) / max(len(predictions), 1)
        return text.strip(), float(confidence)

    return recognize


def arabic_reader(directory):
    from tesserocr import PSM, PyTessBaseAPI

    api = PyTessBaseAPI(path=str(directory), lang='ara', psm=PSM.RAW_LINE)

    def recognize(image):
        api.SetImage(image)
        return api.GetUTF8Text().strip(), api.MeanTextConf() / 100

    return recognize


def read_page(image, readers):
    mask = image.point(lambda v: 255 if v < 165 else 0)
    lines = []
    uncertain = False
    regions = [(top, bottom) for top, bottom in bands(mask) if bottom - top >= 5]
    typical = median([end - start for start, end in regions]) if regions else 0
    for top, bottom in regions:
        strip = mask.crop((0, top, mask.width, bottom))
        left, _, right, _ = strip.getbbox()
        height = bottom - top
        if right - left < 6:
            continue
        # A spanning illustration, a table or two columns must not become
        # a single flowing sentence. Also bound the input width to the LSTM.
        if (height > max(180, mask.height * .17) or right - left > 75 * height
                or b'\x00' * max(2 * height, mask.width // 12) in bytes(strip.getprojection()[0][left:right])):
            uncertain = True
            continue
        box = (left, top, right, bottom)
        # Short last words often have no tall ascenders. Resizing their ink
        # alone to the model's input height would magnify the dots and strokes.
        crop = image.crop(box)
        results = {}
        for code, read in readers.items():
            padding = max(2, height // 8)
            if code == 'jawi' and height < typical * .8 and right - left < 10 * typical:
                padding = min(height, round((typical * 1.25 - height) / 2))
            results[code] = read(ImageOps.expand(crop, padding, 255))
        lines.append((box, results))

    code = next(iter(readers))
    if len(readers) == 2:
        # Many words and letters are shared. Require positive Jawi evidence
        # before choosing the Malay model over Arabic for a whole page.
        sample = ' '.join(results['jawi'][0] for _, results in lines if results['jawi'][1] >= .70)
        marks = re.findall('[ڤڠڽݢڬۏ]', sample)
        words = set(re.findall(r'\w+', sample)) & {'يڠ', 'دان', 'دالم', 'اونتوق', 'دڠن', 'ملايو', 'جاوي', 'بوکو', 'ساي'}
        code = 'jawi' if len(marks) >= 2 or (marks and words) or len(words) >= 2 else 'ara'
    output = []
    for box, results in lines:
        text, confidence = results[code]
        if not text or confidence < (.70 if code == 'jawi' else .40):
            uncertain = True
        if text:
            output.append((box, text))
    return {'code': code, 'lines': output, 'uncertain': uncertain}


def main():
    directory = Path(sys.argv[1])
    readers = {}
    for header in sys.stdin.buffer:
        languages, length = json.loads(header)
        data = sys.stdin.buffer.read(length)
        try:
            for code in languages:
                if code not in readers:
                    readers[code] = jawi_reader(directory / 'jawi.mlmodel') if code == 'jawi' else arabic_reader(directory)
            with Image.open(io.BytesIO(data)) as image:
                result = read_page(image.convert('L'), {code: readers[code] for code in languages})
        except Exception:
            result = None
        print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
