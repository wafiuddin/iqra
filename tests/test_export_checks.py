"""A structurally valid but stale conversion may not be advertised as a download."""
from copy import deepcopy
from pathlib import Path
import shutil
import uuid

import pytest

from backend import epub, worker
from backend.models import Settings


@pytest.mark.parametrize("failure", ["epub", "kepub", None])
def test_release_only_a_matching_download(tmp_path: Path, monkeypatch, failure):
    book = dict(id=uuid.uuid4().hex, settings=Settings(cover_page=None).model_dump(),
                metadata=dict(title="Private fixture"),
                chapters=[dict(id="a", title="Chapter", source_page=1, blocks=[
                    dict(id="b", type="paragraph", text="Personal correction.", source_page=1)])])
    stale = deepcopy(book)
    stale["chapters"][0]["blocks"][0]["text"] = "Old private sentence."
    original = epub.build_epub
    monkeypatch.setattr(epub, "epubcheck_paths", lambda: None)
    if failure == "epub":
        monkeypatch.setattr(epub, "build_epub", lambda _, path, dest: original(stale, path, dest))

    def transform(source, destination, report):
        if failure == "kepub":
            original(stale, tmp_path, destination)
        else:
            shutil.copyfile(source, destination)
        report.update(epub.validate_epub(destination))
        assert report["status"] == "passed"

    monkeypatch.setattr(epub, "build_kepub", transform)
    progress = []
    def record(state):
        progress.append(deepcopy(state))
    if failure:
        with pytest.raises(ValueError, match="section 1"):
            worker.prepare_exports(book, tmp_path, "both", record)
        assert book["validation"]["status"] == "failed"
        assert failure not in book["exports"]
        assert all(failure not in snapshot["exports"] for snapshot in progress)
        assert "private" not in str(book["validation"]).lower()
        assert str(tmp_path) not in str(book["validation"])
        expected = set() if failure == "epub" else {"epub"}
    else:
        worker.prepare_exports(book, tmp_path, "both", record)
        assert book["validation"]["status"] == "passed"
        expected = {"epub", "kepub"}
    assert set(book["exports"]) == expected
    assert book["validation"].get("content", {}) == {fmt: {"blocks": 1, "images": 0} for fmt in expected}
