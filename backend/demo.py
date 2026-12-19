"""Generate an original book sample without fetching copyrighted content."""
from __future__ import annotations

from pathlib import Path
import io

import pymupdf
from PIL import Image, ImageDraw


CHAPTERS = [
    ('A letter for the moon', [
        'At nine minutes past bedtime, a letter fell down Jun\'s chimney. This was unusual for two reasons. Jun did not have a chimney, and the letter was addressed to the moon. He turned the envelope over. On the back, in very small handwriting, someone had written: Please deliver before breakfast.',
        'Jun was a squirrel of modest ambitions. He liked warm toast, tidy shelves, and the particular sound a biscuit made when it snapped. Delivering a letter to the moon was not on his list. But the envelope smelled faintly of cinnamon, and that made it difficult to ignore.',
        'He put on his yellow coat and visited the post office. A moth sat behind the counter, polishing a stamp. The moth inspected the address, then inspected Jun. Finally she handed him a ladder, a paper bag, and a map with no roads on it. The bag, she explained, contained emergency biscuits.',
        'Outside, the moon was hanging above the rooftops like a button that had come loose from the sky. Jun held up the ladder. It was much too short. He ate an emergency biscuit, considered the problem, and decided to ask someone taller.',
    ]),
    ('The cloud with cold feet', [
        'The tallest person Jun knew was a giraffe named Pip, who lived above a hat shop. Pip could reach the top shelf without a stool, but even she could not reach the moon. She did, however, know a cloud. They found it resting on the church roof with a hot-water bottle tucked under one fluffy corner.',
        'The cloud agreed to help on one condition: nobody was to mention the rain. It had spent all Tuesday preparing a very respectable shower, only for everyone to open umbrellas. Jun promised, climbed aboard, and offered the cloud a biscuit. The biscuit disappeared with a small, appreciative rumble.',
        'They drifted over gardens, washing lines, and a pond where the frogs were rehearsing a song. The town grew small enough to fit inside a teacup. Jun looked down and noticed that every lit window seemed to be reading a different story. He wondered which one belonged to him.',
        'Halfway up, the cloud stopped. The moon was looking for its glasses. Without them, it could not read the address on the letter. Jun searched his pockets and found a button, three crumbs, and the map. There, drawn in the corner, was a tiny pair of spectacles. He carefully lifted them off the paper.',
    ]),
    ('Breakfast, eventually', [
        'The moon put on the little glasses and opened the envelope. Inside was an invitation. The sun was having breakfast and wondered whether the moon would like to come. There would be toast, marmalade, and absolutely no speeches. The moon read it twice, then gave Jun a smile so bright that the cloud sneezed.',
        'They found the sun behind a hill, setting out cups. Pip had somehow arrived first and was buttering the toast. The moth from the post office was there too, wearing her best stamp. Nobody asked how she had travelled so quickly. Some things are better left to the postal service.',
        'Jun sat between the sun and the moon, sharing the last emergency biscuit. It was a little soft around the edges, but nobody minded. The cloud warmed its feet. For a few lovely minutes, the whole sky was the colour of apricot jam.',
        'When Jun got home, he hung up his yellow coat and added one item to his list of modest ambitions: keep a few extra biscuits. Then he found a new envelope on the doormat. This one was addressed to the bottom of the sea. Jun made a pot of tea. There was no need to rush breakfast twice.',
    ]),
]


def create_demo_pdf(path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    cover = doc.new_page(width=432, height=648)
    cream, ink, lavender = (0.98, 0.96, 0.91), (0.22, 0.18, 0.32), (0.87, 0.83, 0.96)
    cover.draw_rect(cover.rect, color=None, fill=cream)
    cover.draw_circle((216, 346), 109, color=None, fill=lavender)
    cover.draw_circle((233, 326), 68, color=None, fill=(1, 0.86, 0.48))
    cover.draw_circle((260, 305), 57, color=None, fill=lavender)
    for x, y in [(122, 277), (316, 369), (164, 405), (300, 240)]:
        cover.draw_line((x - 5, y), (x + 5, y), color=ink, width=1.5)
        cover.draw_line((x, y - 5), (x, y + 5), color=ink, width=1.5)
    cover.draw_rect(pymupdf.Rect(171, 351, 257, 408), color=ink, fill=cream, width=1.5)
    cover.draw_polyline([(171, 351), (214, 381), (257, 351)], color=ink, width=1.5)
    cover.insert_textbox(pymupdf.Rect(25, 79, 407, 126), 'THE MOONLIGHT', fontsize=27, fontname='hebo', align=1, color=ink)
    cover.insert_textbox(pymupdf.Rect(25, 121, 407, 184), 'POST OFFICE', fontsize=37, fontname='tiro', align=1, color=ink)
    cover.insert_textbox(pymupdf.Rect(40, 480, 392, 530), 'One small squirrel. One very long delivery.', fontsize=13, fontname='tiit', align=1, color=ink)
    cover.insert_textbox(pymupdf.Rect(40, 561, 392, 600), 'IQRA STUDIO', fontsize=11, fontname='hebo', align=1, color=ink)
    toc = []
    for number, (title, paragraphs) in enumerate(CHAPTERS, 1):
        page = doc.new_page(width=432, height=648)
        toc.append([1, title, page.number + 1])
        page.insert_text((50, 34), 'THE MOONLIGHT POST OFFICE', fontsize=8, color=(0.5, 0.5, 0.5))
        page.insert_text((50, 87), 'CHAPTER ' + str(number), fontsize=9, fontname='helv', color=(0.5, 0.4, 0.25))
        page.insert_textbox(pymupdf.Rect(50, 103, 382, 150), title, fontsize=24, fontname='tiro')
        y = 170
        for index, paragraph in enumerate(paragraphs):
            if y > 480:
                page.insert_text((211, 616), str(page.number), fontsize=9)
                page = doc.new_page(width=432, height=648)
                page.insert_text((50, 34), 'THE MOONLIGHT POST OFFICE', fontsize=8, color=(0.5, 0.5, 0.5))
                y = 75
            rect = pymupdf.Rect(50, y, 382, y + 160)
            remaining = page.insert_textbox(rect, paragraph, fontsize=11.5, fontname='tiro', lineheight=1.45)
            if remaining < 0:
                raise RuntimeError('Demo paragraph did not fit')
            y += 160 - remaining + 18
        page.insert_text((211, 616), str(page.number), fontsize=9)
        if number == 2:
            picture = Image.new('RGB', (840, 360), '#e9e1f5')
            draw = ImageDraw.Draw(picture)
            draw.ellipse((550, 35, 665, 150), fill='#f5cf77')
            draw.ellipse((585, 20, 690, 125), fill='#e9e1f5')
            for x, y in [(85, 55), (265, 100), (440, 55), (735, 160)]:
                draw.line((x-5, y, x+5, y), fill='#514465', width=2)
                draw.line((x, y-5, x, y+5), fill='#514465', width=2)
            draw.polygon([(0, 245), (210, 190), (390, 250), (600, 200), (840, 260), (840, 360), (0, 360)], fill='#b5cfc2')
            for x in [70, 195, 340, 490, 650]:
                draw.rectangle((x, 260, x+65, 355), fill='#526d66')
                draw.polygon([(x-10, 260), (x+32, 225), (x+75, 260)], fill='#514465')
                draw.rectangle((x+20, 280, x+42, 307), fill='#f5cf77')
            image_bytes = io.BytesIO()
            picture.save(image_bytes, format='PNG')
            page = doc.new_page(width=432, height=648)
            page.insert_text((50, 34), 'THE MOONLIGHT POST OFFICE', fontsize=8, color=(0.5, 0.5, 0.5))
            page.insert_image(pymupdf.Rect(50, 180, 382, 322), stream=image_bytes.getvalue())
            page.insert_textbox(pymupdf.Rect(50, 342, 382, 390), 'Every lit window was reading a different story.', fontsize=11, fontname='tiit', align=1)
            page.insert_text((211, 616), str(page.number), fontsize=9)
    doc.set_metadata({'title': 'The Moonlight Post Office', 'author': 'Iqra Studio', 'subject': 'An original short story about a squirrel, a lost letter, and emergency biscuits.', 'keywords': 'sample,fiction,playful'})
    doc.set_toc(toc)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


if __name__ == '__main__':
    create_demo_pdf(Path(__file__).resolve().parents[1] / '.data' / 'sample.pdf')
