"""A format pair can agree even though both books changed since the last build."""
from pathlib import Path
from uuid import uuid4

import pytest

from backend.epub import build_epub, build_kepub
from backend.models import Metadata, Settings
from backend.storage import tool_path
from scripts import compare_samples


def test_nested_page_labels_survive_conversion(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_samples, "SIZES", [(360, 740)])
    book = dict(id=uuid4().hex, metadata=Metadata(title="Harbour").model_dump(),
                settings=Settings(cover_page=None).model_dump(),
                chapters=[dict(title="Tides", source_page=2, blocks=[
                    dict(id="shore", type="paragraph", source_page=2, text="They reached the shore.")
                ])])
    epub = build_epub(book, tmp_path, tmp_path / "shore.epub")
    paths = [epub]
    if tool_path("kepubify"):
        paths.append(build_kepub(epub, tmp_path / "shore.kepub.epub"))
    for path in paths:
        (screens, positions), = compare_samples.snapshots(path, False)
        assert len(positions) == 1
        label, target = positions[0]
        assert label == "2" and 0 < target <= len(screens)


@pytest.mark.parametrize("screens, positions, changed", [
    ([1, 2], [("2", 1)], False),
    ([1, 2, 3], [("2", 1)], True),
    ([1], [("2", 1)], True),
    ([1, 9], [("2", 1)], True),
    ([1, 2], [("2", 2)], True),
    ([1, 2], [("2", 0)], True),
])
def test_each_format_is_compared_with_its_previous_edition(monkeypatch, screens, positions, changed):
    def snapshots(path, graphic):
        if path == Path("new/note.kepub.epub"):
            yield screens, positions
        else:
            yield [1, 2], [("2", 1)]

    monkeypatch.setattr(compare_samples, "snapshots", snapshots)
    monkeypatch.setattr(compare_samples, "SIZES", [(360, 740)])
    assert compare_samples.compare(Path("old"), Path("new")) is changed
