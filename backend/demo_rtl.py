"""Original, locally typeset Arabic and Malay Jawi stories for the library."""
from __future__ import annotations

from html import escape
from pathlib import Path
from typing import NamedTuple


class Story(NamedTuple):
    title: str
    description: str
    language: str
    chapters: list[tuple[str, list[str]]]


SAMPLES = {
    'arabic': Story(
        'بستان الغيوم',
        'في علبة شاي على سطح البيت، تزرع زهرة بذرة صغيرة. هل ينبت منها المطر؟',
        'ar',
        [
            ('البذرة التي عطست', [
                'كانت زهرة تزرع في علب الشاي على سطح بيتها كل ما تجد له بذورًا. كتبت على كل علبة اسم النبتة. هذه للنعناع، وهذه للريحان، وتلك للفلفل الأحمر. وبقيت علبة بلا اسم.',
                'ذات صباح سقط شيء صغير في إبريقها. حسبته حبة لؤلؤ، حتى عطس. تطاير من حوله رذاذ بارد وابتلت أرنبة أنفها.',
                'دفنت الحبة في العلبة الفارغة، وسقتها ملعقة من الماء. وبعد قليل خرج من التراب خيط أخضر، وفي طرفه غيمة بيضاء بحجم حبة مشمش.',
                'أصغت زهرة إلى الغيمة. لم تسمع رعدًا. سمعت فُواقًا.',
            ]),
            ('مطر في المكان الخطأ', [
                'مع كل شهقة كانت الغيمة تمطر قطرة واحدة. حملت زهرة العلبة إلى النعناع، فسقطت القطرة في حذائها. نقلتها إلى الفلفل، فسقطت القطرة في كوب أبيها.',
                'قال أبوها وهو يرفع الكوب فوق رأسه: «لا بأس. كنت أريد شايًا خفيفًا على أي حال».',
                'جاءت من الزقاق رائحة خبز ساخن. مالت الغيمة فوق السور، وامتد الخيط الأخضر حتى بلغ شرفة الخباز. هناك، في أصيص متشقق، تدلت أوراق نبتة عطشى.',
                'انقطع الفواق. هطل المطر.',
            ]),
            ('ملاعق على السور', [
                'في الصباح طرق الخباز بابهم وفي يده رغيف تفوح منه رائحة الزعتر. سأل: «من منكم سقى زعتري؟» فأشارت زهرة إلى السماء.',
                'على السطح وجدت الغصن عاريًا. بحثت عن غيمتها في كل مكان. وعندما رفعت غطاء إبريقها، سمعت عطسة. ثم عطسة أخرى.',
                'وضعت زهرة على السور صفًا من علب الشاي، وبجانب كل علبة ملعقة. جاء أطفال الحي يحملون الماء ويسألون ماذا سيزرعون.',
                'أخذت زهرة قلمها. ولأول مرة كتبت على علبة قبل أن تزرع فيها شيئًا: «مطر خفيف، يختار بنفسه أين ينزل».',
            ]),
        ],
    ),
    'jawi': Story(
        'ڤراهو کچيل ميرا',
        'ڤراهو کرتس ميرا ممباوا ڤسن کسبرڠ سوڠاي. سياڤاکه يڠ اکن منرڠي جالنڽ؟',
        'ms-Arab',
        [
            ('سهلاي کرتس', [
                'ڤتڠ ايت هوجن تورون دکامڤوڠ ميرا. اءير سوڠاي ناءيق سمڤاي کأنق تڠݢ رومه نينيق. ميرا دودوق دتڠݢ سمبيل مليڤت سهلاي کرتس ميره.',
                'دسبرڠ سوڠاي اد سبواه رومه کچيل. دسيتو تيڠݢل سڤوڤو ميرا، علي. هاري ايت هاري جادي علي.',
                'ميرا منوليس ڤسن دباوه ليڤتن کرتس ايت. سلامت هاري جادي، علي! ايسوق کيت ماکن کيک برسام.',
                'اڤابيلا هوجن ردا، ميرا ملتقکن ڤراهو ايت دأتس اءير. بارو سهاج ڤراهو ايت برݢرق، اڠين ڤون ماتي.',
            ]),
            ('لمڤو کچيل', [
                'ڤراهو ايت ترسڠکوت ڤد اکر ڤوکوق دتڤي سوڠاي. هاري سوده ݢلڤ. ڤراهو ميرا هيلڠ دري ڤندڠن.',
                'تيبا٢، ساتو تيتيق چهاي مونچول دچله داءون. سأيکور کليڤ٢ هيڠݢڤ دأتس ڤراهو ميرا! کمودين داتڠ سأيکور لاݢي.',
                'سأيکور کاتق ملومڤت دري اکر ايت کدالم اءير. کوچقن اءير ممبيبسکن ڤراهو ميره ايت.',
                'دري تڠݢ، ميرا نمڤق دوا لمڤو کچيل برݢرق ڤرلاهن٢ کأره رومه علي.',
            ]),
            ('سورت بالسن', [
                'دسبله سان، علي سدڠ مڠڠکت کاسوتڽ اڤابيلا ديا ترنمڤق دوا تيتيق چهاي دباوه تڠݢ.',
                'ديا مڠڠکت ڤراهو ايت لالو ممبوک ليڤتنڽ. علي ترسڽوم. ديا ماسوق کرومه دان کلوار سمولا دڠن سهلاي کرتس بيرو.',
                'ڤاݢي ايسوقڽ، ميرا منموکن سبواه ڤراهو بيرو دأتس کاسوتڽ. ڤد ليڤتن کرتس ايت اد دوا ڤاته ڤرکاتاءن.',
                '“کيک اڤ؟”',
            ]),
        ],
    ),
}


def _map_glyphs(page, source: str) -> None:
    """Give shaped glyphs correct Unicode for search, copy and screen readers.

    The built-in Naskh font has contextual forms with no Unicode mapping
    (including medial nga and initial ga). The typesetter emits one glyph
    per letter here. Use the original text to supply the PDF's ToUnicode map.
    """
    doc = page.parent
    letters = iter(''.join(source.split()))
    mappings = {}
    # Map both Naskh and the fallback font for mirrored punctuation.
    for run in page.get_texttrace():
        mapping = mappings.setdefault(run['font'].removesuffix('-Regular'), {})
        for code, glyph, *_ in run['chars']:
            char = chr(code) if chr(code).isspace() else next(letters, None)
            if not glyph or not char or mapping.setdefault(glyph, char) != char:
                raise ValueError('Ambiguous glyph in the sample story.')
    if next(letters, None):
        raise ValueError('Missing glyph in the sample story.')

    for xref, _, subtype, name, *_ in page.get_fonts():
        if subtype != 'Type0':
            continue
        mapping = mappings[name.removesuffix(' Regular').replace(' ', '')]
        pairs = [f'<{gid:04X}> <{ord(c):04X}>' for gid, c in sorted(mapping.items())]
        sections = []
        for offset in range(0, len(pairs), 100):
            group = pairs[offset:offset + 100]
            sections.extend([f'{len(group)} beginbfchar', *group, 'endbfchar'])
        cmap = int(doc.xref_get_key(xref, 'ToUnicode')[1].split()[0])
        stream = doc.xref_stream(cmap)
        prefix, marker, _ = stream.partition(b'endcodespacerange')
        _, end, suffix = stream.partition(b'endcmap')
        doc.update_stream(cmap, b'\n'.join([prefix + marker, '\n'.join(sections).encode(), end + suffix]))


def _typeset(page, language, bounds, lines, size, color, *, centered=False):
    """Use the bundled Noto Naskh font with shaping and bidirectional layout."""
    import pymupdf

    markup = ''.join(f'<div lang="{language}" dir="rtl">{escape(line)}</div>' for line in lines)
    css = (f'body,div {{ margin:0; padding:0; font-size:{size}pt; color:{color}; '
           f'line-height:1.8; text-align:{"center" if centered else "start"}; }}'
           'div + div { margin-top:16pt; }')
    spare, _ = page.insert_htmlbox(pymupdf.Rect(*bounds), markup, css=css, scale_low=1)
    if spare < 0:
        raise ValueError('Sample story did not fit the printed page.')


def create_demo_pdf(path: str | Path, sample: str) -> None:
    import pymupdf

    story = SAMPLES[sample]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        cover = doc.new_page(width=432, height=648)
        art = Path(__file__).resolve().parent / 'artwork' / f'{sample}.svg'
        with pymupdf.open(art) as svg:
            scale = 1800 / svg[0].rect.height
            cover.insert_image(cover.rect, pixmap=svg[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale)))
        ink = '#432448' if sample == 'arabic' else '#ffeabc'
        _typeset(cover, story.language, (20, 34, 412, 135), [story.title], 54, ink, centered=True)
        _typeset(cover, story.language, (75, 142, 357, 220), [story.description], 15, ink, centered=True)
        cover.insert_textbox(pymupdf.Rect(15, 602, 417, 635), 'Iqra Studio', fontname='hebo', fontsize=13,
                             color=(1, .94, .79), align=1)
        _map_glyphs(cover, story.title + story.description + 'Iqra Studio')

        toc = []
        for number, (title, paragraphs) in enumerate(story.chapters, 1):
            page = doc.new_page(width=432, height=648)
            toc.append([1, title, page.number + 1])
            _typeset(page, story.language, (42, 48, 390, 108), [title], 28, '#194f5b')
            page.draw_line((42, 119), (390, 119), width=.75, color=(.83, .65, .40))
            _typeset(page, story.language, (42, 142, 390, 588), paragraphs, 18, '#1a2a32')
            page.insert_textbox(pymupdf.Rect(42, 607, 390, 635), str(number), fontname='tiro', fontsize=12,
                                color=(.22, .33, .37), align=1)
            _map_glyphs(page, title + ''.join(paragraphs) + str(number))
        doc.set_metadata({'title': story.title, 'author': 'Iqra Studio', 'subject': story.description})
        doc.set_toc(toc)
        doc.xref_set_key(doc.pdf_catalog(), 'Lang', f'({story.language})')
        doc.xref_set_key(doc.pdf_catalog(), 'ViewerPreferences', '<</Direction /R2L>>')
        doc.save(path, garbage=4, deflate=True)
