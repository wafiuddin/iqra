"""Create a blank hardware test matrix next to the original example books."""
import csv


def write_log(directory):
    with (directory / "device-checks.csv").open("x", newline="", encoding="utf-8") as stream:
        write = csv.writer(stream).writerow
        write(["Model", "Firmware", "Format", "Sample", "Check", "Result", "First affected PDF page", "Steps or observation"])
        for book in sorted(directory.glob("*.pdf")):
            case = book.stem
            checks = ["Details and cover", "Turn and resume"]
            if case in {"comic", "manga"}:
                checks += ["Panel edges and lettering", "Direction, pan and zoom"]
            elif case == "note":
                checks += ["Open note", "Return to reference"]
            else:
                checks += ["Chapter destinations", "Resize and reflow"]
                if case in {"arabic", "jawi"}:
                    checks.append("Joining, dots, marks and direction")
            for fmt, ext in [("EPUB", ".epub"), ("KEPUB", ".kepub.epub")]:
                if not book.with_suffix(ext).is_file():
                    raise ValueError(f"Missing {fmt} for {case}")
                for check in checks:
                    write(["", "", fmt, case, check, "untested", "", ""])
