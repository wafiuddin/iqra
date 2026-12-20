import csv
import pytest
from scripts.device_log import write_log


def test_device_checks_never_imply_a_hardware_result_or_replace_observations(tmp_path):
    for name in ("arabic", "comic", "note"):
        for ext in (".pdf", ".epub", ".kepub.epub"):
            (tmp_path / (name + ext)).touch()
    write_log(tmp_path)
    path = tmp_path / "device-checks.csv"
    with path.open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 26
    assert all(r["Result"] == "untested" and not r["Model"] for r in rows)
    assert {r["Format"] for r in rows if r["Check"] == "Return to reference"} == {"EPUB", "KEPUB"}
    with pytest.raises(FileExistsError):
        write_log(tmp_path)
