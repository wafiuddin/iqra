from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("IQRA_DATA_DIR", os.environ.get("FOLIO_DATA_DIR", str(ROOT / ".data")))).resolve()
BOOKS = DATA / "books"
TOOLS = ROOT / ".tools"
RTL_PYTHON = TOOLS / "kraken" / "bin" / "python"


def now():
    return datetime.now(timezone.utc).isoformat()


def book_dir(book_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", book_id):
        raise FileNotFoundError("Book not found")
    return BOOKS / book_id


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".write-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def atomic_bytes(path: Path, value: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".write-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_book(book_id: str):
    return json.loads((book_dir(book_id) / "book.json").read_text(encoding="utf-8"))


def save_book(book):
    book["updated_at"] = now()
    atomic_json(book_dir(book["id"]) / "book.json", book)


def tool_path(name):
    import shutil

    configured = os.environ.get(name.upper() + "_PATH")
    if configured and Path(configured).is_file():
        return configured
    local = TOOLS / name
    if local.is_file():
        return str(local)
    return shutil.which(name)


def ocr_directory():
    return Path(os.environ.get("TESSDATA_PREFIX", str(TOOLS / "tessdata")))


def ocr_languages():
    directory = ocr_directory()
    codes = [p.stem for p in directory.glob("*.traineddata")
             if p.is_file() and p.stem not in {"osd", "jawi"} and re.fullmatch(r"[A-Za-z_]+", p.stem)]
    if RTL_PYTHON.is_file() and (directory / "jawi.mlmodel").is_file():
        codes.append("jawi")
    return sorted(codes)


def automatic_ocr_languages(installed):
    # Keep the primary model stable regardless of file order or extra packs.
    return [code for code in ("eng", "msa", "ind", "ara", "jawi") if code in installed]


def resolve_ocr_language(requested: str):
    """Resolve the installed models for both page and metadata OCR."""
    installed = ocr_languages()
    if requested == "auto":
        return "+".join(automatic_ocr_languages(installed)) or None
    if not re.fullmatch(r"[A-Za-z_]+(?:\+[A-Za-z_]+)*", requested):
        raise ValueError("Choose valid OCR language codes such as eng or eng+msa.")
    # Honor explicit combinations in order. Missing packs use the image fallback.
    return requested if all(code in installed for code in requested.split("+")) else None


def epubcheck_paths():
    import shutil

    configured_jar = os.environ.get("EPUBCHECK_JAR")
    jars = list((TOOLS / "epubcheck").glob("**/epubcheck.jar"))
    jar = Path(configured_jar) if configured_jar else (jars[0] if jars else None)
    configured_java = os.environ.get("JAVA_HOME")
    java = str(Path(configured_java) / "bin" / "java") if configured_java else None
    if not java:
        candidates = list((TOOLS / "java").glob("**/bin/java"))
        java = str(candidates[0]) if candidates else shutil.which("java")
    if jar and jar.is_file() and java:
        return java, str(jar)
    return None
