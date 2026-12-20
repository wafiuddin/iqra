"""Measure simultaneous resident memory, elapsed time and logical bytes for synthetic imports."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

import pymupdf
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def fixture(count, scanned):
    with pymupdf.open() as doc:
        doc.set_metadata(dict(title="The Night Ferry", author="Iqra Studio"))
        for n in range(1, count + 1):
            page = doc.new_page()
            for i in range(24):
                page.insert_text((58, 70 + 29 * i),
                                 f"At stop {n} the captain greeted passenger {i+1} and checked the route to the lighthouse.")
            if scanned:
                data = page.get_pixmap(dpi=150).tobytes("jpeg")
                doc.delete_page(-1)
                page = doc.new_page()
                page.insert_image(page.rect, stream=data)
        return doc.tobytes(deflate=True)


def resident():
    # Sample the application and its currently running descendants together.
    report = subprocess.check_output(["ps", "-axo", "pid=,ppid=,rss=,comm="], text=True)
    processes = {}
    for line in report.splitlines():
        pid, parent, rss, cmd = line.split(maxsplit=3)
        if Path(cmd).name != "ps":
            processes.setdefault(int(parent), []).append((int(pid), int(rss)))
        if int(pid) == os.getpid():
            total = int(rss)
    todo = [os.getpid()]
    while todo:
        for pid, rss in processes.get(todo.pop(), []):
            total += rss
            todo.append(pid)
    return round(total / 1024, 1)


def main():
    with tempfile.TemporaryDirectory(prefix="iqra-measure-") as temp:
        os.environ["IQRA_DATA_DIR"] = temp
        from backend import main as studio
        from backend.storage import BOOKS
        assert BOOKS.parent.resolve() == Path(temp).resolve()
        cases = {"text": fixture(100, False), "scan": fixture(12, True), "short": fixture(3, False)}
        with TestClient(studio.app) as client:
            for case, keys in [("text", ["text"]), ("scan", ["scan"]), ("queue", ["short","scan","text"])]:
                start, peak, jobs = time.monotonic(), resident(), []
                params = {"batch_id": str(uuid.uuid4())} if len(keys) > 1 else {}
                for key in keys:
                    result = client.post("/api/books", params=params, files={"file": (key+".pdf", cases[key])},
                                         data={"settings": json.dumps({"ocr_language":"eng","cover_page":None})})
                    jobs.append(result.raise_for_status().json()["id"])
                while any(key in studio.jobs for key in jobs):
                    peak = max(peak, resident())
                    if time.monotonic() - start > 900:
                        raise RuntimeError("Import exceeded 15 minutes")
                    time.sleep(.15)
                size = sum(p.stat().st_size for key in jobs for p in (BOOKS/key).rglob("*") if p.is_file())
                print(case, round(time.monotonic() - start, 1), "s", peak, "MiB peak", round(size/2**20, 2), "MiB saved", flush=True)
                for key in jobs:
                    b = client.get("/api/books/"+key).json()
                    assert b["status"] == "ready" and b["validation"]["status"] == "passed" and not b.get("error"), b.get("error")
                    assert set(b["exports"]) == {"epub", "kepub"}
                    print(b["stats"]["pages"], "pages", b["stats"]["ocr_pages"], "OCR", b["stats"]["preserved_pages"], "images")


if __name__ == "__main__":
    main()
