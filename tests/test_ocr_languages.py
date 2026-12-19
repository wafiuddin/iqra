"""Check local language selection even on machines without OCR data."""
import sys

import pytest

from backend import main, storage
from backend.models import Settings
from scripts import bootstrap_tools


def test_setup_installs_all_default_ocr_packs(monkeypatch, tmp_path):
    downloads = []
    monkeypatch.setattr(bootstrap_tools, "TOOLS", tmp_path)
    monkeypatch.setattr(bootstrap_tools, "install_kepubify", lambda: None)
    monkeypatch.setattr(bootstrap_tools, "download", lambda url, target, checksum=None: downloads.append(target.name))
    runtimes = []
    monkeypatch.setattr(bootstrap_tools, "install_rtl_runtime", runtimes.append)
    monkeypatch.setattr(sys, "argv", ["bootstrap_tools.py"])
    bootstrap_tools.main()
    assert runtimes == [True]
    assert sorted(downloads) == ["ara.traineddata", "eng.traineddata", "ind.traineddata",
                                 "jawi.mlmodel", "msa.traineddata", "osd.traineddata"]


@pytest.mark.parametrize("installed,expected", [
    (["ind", "eng", "msa", "fra"], "eng+msa+ind"),
    (["ind", "ara", "eng", "msa"], "eng+msa+ind+ara"),
    (["ara"], "ara"),
    (["msa", "ind"], "msa+ind"),
    (["eng"], "eng"),
    (["ind"], "ind"),
    ([], None),
])
def test_new_imports_and_health_use_available_default_packs(monkeypatch, tmp_path, installed, expected):
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    for code in installed + ["osd"]:
        (tmp_path / (code + ".traineddata")).touch()
    health = main.health()
    assert health["ocr_languages"] == sorted(installed)
    assert health["ocr_auto_languages"] == (expected.split("+") if expected else [])
    assert storage.resolve_ocr_language(Settings().ocr_language) == expected


def test_explicit_language_order_and_missing_packs(monkeypatch, tmp_path):
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    for code in ("eng", "msa"):
        (tmp_path / (code + ".traineddata")).touch()
    assert storage.resolve_ocr_language("eng") == "eng"
    assert storage.resolve_ocr_language("msa+eng") == "msa+eng"
    assert storage.resolve_ocr_language("ind") is None
    assert storage.resolve_ocr_language("eng+ind") is None


def test_jawi_needs_its_own_model_and_runtime(monkeypatch, tmp_path):
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    monkeypatch.setattr(storage, "RTL_PYTHON", tmp_path / "python")
    for code in ("ara", "msa", "jawi", "jav"):
        (tmp_path / (code + ".traineddata")).touch()
    (tmp_path / "jawi.mlmodel").touch()
    assert storage.resolve_ocr_language("jawi") is None
    storage.RTL_PYTHON.touch()
    assert storage.resolve_ocr_language("jawi") == "jawi"
    assert storage.resolve_ocr_language("auto") == "msa+ara+jawi"
    assert main.health()["ocr_auto_languages"] == ["msa", "ara", "jawi"]
    (tmp_path / "jawi.mlmodel").unlink()
    assert storage.resolve_ocr_language("jawi") is None
