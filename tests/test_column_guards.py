"""Reject misleading gaps before changing an established reading order."""
import pytest

from backend.columns import uneven_columns


def row(x, y, text="The tide is coming in very quickly.", **extra):
    return dict(text=text, bbox=(x, y, x + 185, y + 12), size=10, dir=(1, 0), **extra)


def lanes(x=265):
    return [row(left, 100 + i * 26) for left in (40, x) for i in range(6)]


def test_parallel_prose_defines_a_gutter_away_from_the_page_center():
    lines = lanes()
    middle, top = uneven_columns(lines[::-1], 612, 10)
    assert 225 < middle < 265 and top == 100


@pytest.mark.parametrize("case", ["short", "staggered", "bridge", "thin", "few", "ocr", "sideways", "rtl", "dates"])
def test_apparent_columns_do_not_override_structured_or_uncertain_text(case):
    lines = lanes()
    if case == "short":
        lines[6:] = [row(265, 100 + i * 26, "A label") for i in range(6)]
    if case == "dates":
        lines[:6] = [row(40, 100 + i * 26, "15 / 05 / 1940 – 16 / 05 / 1940") for i in range(6)]
    if case == "staggered":
        lines[6:] = [row(265, 320 + i * 26) for i in range(6)]
    if case == "bridge":
        lines.append(dict(row(40, 143), bbox=(40, 143, 500, 155)))
    if case == "thin":
        lines = lanes(235)
    if case == "few":
        lines = lines[:-2]
    if case == "ocr":
        lines[0]["_ocr"] = True
    if case == "sideways":
        lines[0]["dir"] = (0, 1)
    if case == "rtl":
        lines[0]["text"] = "على الشاطئ"
    assert uneven_columns(lines, 612, 10) is None
