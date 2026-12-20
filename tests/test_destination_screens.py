"""A structurally valid fragment can still jump to the wrong rendered page."""
import uuid

import pymupdf
from PIL import Image

from backend.epub import build_epub, build_kepub, validate_structure
from backend.models import Metadata, Settings
from backend.storage import tool_path


def test_source_links_reach_visible_blocks_inside_a_long_chapter(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    Image.new("RGB", (220, 60), "navy").save(assets / "plate.png")
    blocks = []
    kinds = ["toc-entry", "paragraph", "heading", "list-item", "quote", "index-entry", "footnote", "image"]
    for number, kind in enumerate(kinds, 1):
        block = dict(id=f"spot-{number}", type=kind, source_page=number, text=f"Spot{number} here")
        if kind == "image":
            block.update(src="plate.png", alt="A dark blue stripe")
        if kind == "toc-entry":
            block.update(target_page=4, page_label="iv")
        blocks.append(block)
        for i in range(4):
            blocks.append(dict(id=f"p-{number}-{i}", type="paragraph", source_page=number,
                               text="The small ferry sets out to cross the sound. " * 5))
    book = dict(id=uuid.uuid4().hex, metadata=Metadata(title="Lookouts").model_dump(),
                settings=Settings(cover_page=None).model_dump(),
                chapters=[dict(title="The sound", source_page=1, blocks=blocks)])
    epub = build_epub(book, tmp_path, tmp_path / "original.epub")
    paths = [epub]
    if tool_path("kepubify"):
        build_kepub(epub, tmp_path / "sample.kepub.epub")
        paths.append(tmp_path / "sample.kepub.epub")
    for path in paths:
        assert validate_structure(path) == []
        with pymupdf.open(path) as doc:
            for width, height, font in [(360, 740, 16), (360, 740, 22), (758, 1024, 22)]:
                doc.layout(width=width, height=height, fontsize=font)
                screens = []
                for number, kind in enumerate(kinds, 1):
                    target = doc.resolve_link(f"EPUB/chapter-1.xhtml#page-{number}")[0]
                    assert 0 <= target < len(doc), (path.name, width, font, kind)
                    visible = doc[target].get_text()
                    if kind == "image":
                        assert doc[target].get_image_info()
                    else:
                        assert f"Spot{number}" in visible, (path.name, width, font, kind, target)
                    screens.append(target)
                assert screens == sorted(screens) and screens[3] > screens[0]
                assert any(link.get("page") == screens[3] for link in doc[screens[0]].get_links())
