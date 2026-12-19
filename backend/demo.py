"""Generate original sample books from local stories and shelf artwork."""
from __future__ import annotations

import io
from pathlib import Path
from typing import NamedTuple

if __package__:
    from . import demo_graphic, demo_rtl
else:  # Support running this sample generator directly.
    import demo_graphic, demo_rtl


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


class Sample(NamedTuple):
    title: str
    description: str
    chapters: list[tuple[str, list[str]]]


SAMPLES = {
    **demo_rtl.SAMPLES,
    **demo_graphic.SAMPLES,
    'moon': Sample(
        'The Moonlight Post Office',
        'An original short story about a squirrel, a lost letter, and emergency biscuits.',
        CHAPTERS,
    ),
    'tide': Sample(
        'The Pocket Ocean',
        'A tiny boat in Lina’s pocket needs a lighthouse to guide it home.',
        [
            ('Salt in the seams', [
                'The first time Lina heard a gull in the pocket of her raincoat, she shook out the crumbs. The second time, she put in a hand. A wave ran up her sleeve.',
                'She was halfway up the spiral stairs of the lighthouse. She sat down on step forty-three and held the pocket open. There, between a bus ticket and a very damp mint, a little red sail bobbed on a blue sea.',
                'A woman in a striped jersey stood in the stern of a boat the size of a walnut. She cupped her hands around her mouth. Lina bent so close that a flying fish brushed the tip of her nose.',
                '"Have you seen our light?" the woman called. "We have the whole island choir on board, and the fog has swallowed the harbour."',
            ]),
            ('A spoonful of light', [
                'Lina counted eleven singers huddled under the sail. One of them was playing a large brass instrument very quietly into his hat.',
                '"What does your light look like?" she asked. The captain tapped the rail twice, waited, then tapped once more. "Two quick flashes and a long one. Just like that."',
                'At the top of the stairs, Mum was polishing the great glass lens. Lina tried holding her pocket up to the lamp. The whole sea turned white. Eleven small voices yelled, "Too bright!"',
                'On the windowsill lay the spoon Mum used to stir her tea. Lina wiped it on her knee. A speck of light danced on the ceiling. She tilted the spoon until the speck slipped into her pocket.',
            ]),
            ('The island choir', [
                'Two quick flashes. One long one. Lina did it again. On the third try a tiny light answered, deep in the seam where the lining met the coat.',
                'The boat turned. Out of the fog came a stone pier, a row of yellow houses and a lighthouse with a little red door. A man in slippers was hurrying up the path with a box of matches.',
                'When the last singer stepped ashore, the captain raised her hand. Eleven voices sang a song so lovely that Mum came down from the ladder to listen. Even the man with the brass instrument took off his hat.',
                'The next morning Lina found a small silver coin in her pocket. On one side was a lighthouse. On the other, in letters she needed a magnifying glass to read, were the words ADMIT TWO.',
            ]),
        ],
    ),
    'garden': Sample(
        'The Midnight Garden',
        'At midnight, a cat takes Sami to hear the flowers sing.',
        [
            ('Three knocks', [
                'Sami knew three things about the cat next door. Her name was Toast. She could open the kitchen window from either side. And at one minute to midnight, she knocked.',
                'Tap. Tap. Tap. Sami lifted the latch. Toast dropped a white jasmine flower on his slipper, hopped down into the garden and looked back at him. She had dressed for the occasion. A blue ribbon held her whiskers out of her eyes.',
                'He followed her past the sleeping hens to the old greenhouse. Someone had set out a row of empty flowerpots, upside down. Toast sat on one. Sami sat on the biggest.',
                'The clock in the hall began to strike twelve. On the last stroke, every bud in the greenhouse opened its mouth.',
            ]),
            ('Room for a low note', [
                'The jasmine sang first, in little silver squeaks that tickled his ears. The moonflowers answered in long, smooth notes. A row of snapdragons supplied the snaps.',
                'Toast lifted her tail. The whole greenhouse fell quiet. She pointed with the tip of it at a bare patch of earth between two ferns.',
                'Sami knew what had stood there. That afternoon he and his aunt had carried a great clay pot of lilies out to the porch. They had needed a wheelbarrow, a plank and quite a lot of lemonade.',
                'From the porch came a low, lonely hum. Toast flicked her tail again. The jasmine tried to sing the low part. It sounded like a kettle asking to be taken off the stove.',
            ]),
            ('Seats on the porch', [
                'Sami looked at the empty flowerpots. Then he picked up his seat and carried it outside. Toast followed, walking backwards to keep an eye on the singers.',
                'He propped open both greenhouse doors. On the porch he turned the lilies to face the garden. A little breeze came through, smelling of warm bricks and mint.',
                'Toast gave the downbeat. The low notes rolled across the lawn. The high ones came skipping back. This time Sami could hear where his own part went. He whistled it through the gap left by his missing tooth.',
                'At breakfast his aunt asked why all the flowerpots were upside down on the porch. Sami was still thinking of an answer when a hen arrived, climbed onto the front one and settled in for the show.',
            ]),
        ],
    ),
    'cloud': Sample(
        'A Map of the Clouds',
        'Nora and her grandfather chase a missing mountain by balloon.',
        [
            ('A pencil on a string', [
                'On her first day as an assistant mapmaker, Nora was given a pencil, a ball of string and a red balloon the size of a house.',
                '"Tie the string to the pencil," said Grandpa. "If you drop it, we have to go all the way down to get it." He showed her a little dent in the basket where he had once tried to catch an ink bottle.',
                'Their first job was to check a map Grandpa had drawn as a boy. It showed the village, the river and a row of four mountains. The last one had a long crooked nose. Under it he had written, in very careful letters, Uncle Bert.',
                'Nora leaned out of the basket. She counted the mountains twice. There were only three.',
            ]),
            ('Over the pass', [
                'They floated over the pass and looked behind the three mountains. There was a lake, a goat and a second goat standing on a picnic table. No Uncle Bert.',
                '"Where were you when you drew this?" Nora asked. Grandpa pointed down at the bakery. "On the flour bin. Every morning I sat there while my father made the first batch of rolls."',
                'They landed in the meadow and bought two warm rolls. From the bakery window Nora could see the same three peaks. Then, just as she took a bite, a long crooked nose rose above the trees.',
                'Grandpa left his change on the counter. Nora took the rolls. They ran for the balloon.',
            ]),
            ('Breakfast weather', [
                'By the time they caught up, Uncle Bert was halfway across the lake. A flock of swifts flew straight through his chin. He was a mountain of cloud.',
                'From above, Nora could see more clouds rising out of the warm valley. The wind squeezed each one through a gap in the ridge. Out came another nose, another chin, another Uncle Bert.',
                '"How do you put that on a map?" Grandpa asked. Nora turned over the paper. On the back she drew the gap, the wind and a whole family of floating mountains. Below them she wrote, Best seen at breakfast.',
                'Grandpa borrowed her pencil to add the bakery. It slipped through his fingers. For a moment they watched it fall. Then Nora felt a tug on her string.',
            ]),
        ],
    ),
}


def create_demo_pdf(path: str | Path, sample: str = 'moon') -> None:
    # Only the worker renders pages. The server needs just the catalogue.
    if sample in demo_rtl.SAMPLES:
        return demo_rtl.create_demo_pdf(path, sample)
    if sample in demo_graphic.SAMPLES:
        return demo_graphic.create_demo_pdf(path, sample)
    import pymupdf
    from PIL import Image, ImageDraw

    story = SAMPLES[sample]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    cover = doc.new_page(width=432, height=648)
    artwork = Path(__file__).resolve().parents[1] / 'frontend' / 'src' / 'brand' / 'samples' / f'{sample}.svg'
    with pymupdf.open(artwork) as svg:
        scale = 1800 / svg[0].rect.height
        cover.insert_image(cover.rect, pixmap=svg[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale)))
    # Give the illustrated front page a searchable text layer for PDF readers.
    cover.insert_textbox(pymupdf.Rect(25, 75, 407, 180), story.title, fontsize=25, fontname='tiro', align=1, render_mode=3)
    cover.insert_textbox(pymupdf.Rect(35, 461, 397, 550), story.description.replace('’', "'"), fontsize=13, fontname='tiit', align=1, render_mode=3)
    cover.insert_textbox(pymupdf.Rect(35, 556, 397, 600), 'Iqra Studio', fontsize=11, fontname='hebo', align=1, render_mode=3)
    toc = []
    for number, (title, paragraphs) in enumerate(story.chapters, 1):
        page = doc.new_page(width=432, height=648)
        toc.append([1, title, page.number + 1])
        page.insert_text((50, 34), story.title.upper(), fontsize=8, color=(0.5, 0.5, 0.5))
        page.insert_text((50, 87), 'CHAPTER ' + str(number), fontsize=9, fontname='helv', color=(0.5, 0.4, 0.25))
        page.insert_textbox(pymupdf.Rect(50, 103, 382, 150), title, fontsize=24, fontname='tiro')
        y = 170
        for paragraph in paragraphs:
            if y > 480:
                page.insert_text((211, 616), str(page.number), fontsize=9)
                page = doc.new_page(width=432, height=648)
                page.insert_text((50, 34), story.title.upper(), fontsize=8, color=(0.5, 0.5, 0.5))
                y = 75
            rect = pymupdf.Rect(50, y, 382, y + 160)
            remaining = page.insert_textbox(rect, paragraph, fontsize=11.5, fontname='tiro', lineheight=1.45)
            if remaining < 0:
                raise RuntimeError('Demo paragraph did not fit')
            y += 160 - remaining + 18
        page.insert_text((211, 616), str(page.number), fontsize=9)
        if sample == 'moon' and number == 2:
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
            page.insert_text((50, 34), story.title.upper(), fontsize=8, color=(0.5, 0.5, 0.5))
            page.insert_image(pymupdf.Rect(50, 180, 382, 322), stream=image_bytes.getvalue())
            page.insert_textbox(pymupdf.Rect(50, 342, 382, 390), 'Every lit window was reading a different story.', fontsize=11, fontname='tiit', align=1)
            page.insert_text((211, 616), str(page.number), fontsize=9)
    doc.set_metadata({'title': story.title, 'author': 'Iqra Studio', 'subject': story.description, 'keywords': 'sample,fiction,playful'})
    doc.set_toc(toc)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


if __name__ == '__main__':
    create_demo_pdf(Path(__file__).resolve().parents[1] / '.data' / 'sample.pdf')
