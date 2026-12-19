"""Real PDF regressions for press-ready pages with slugs and outlined text."""
import re
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from backend.extract import extract_document


def convert(source, target, **settings):
    return extract_document(str(source), str(target), {"cover_page": None, **settings})


def all_blocks(result):
    return [block for chapter in result["chapters"] for block in chapter["blocks"]]


def test_native_prose_is_not_rasterized_by_rotated_margins_or_offpage_print_marks(tmp_path):
    source = tmp_path / "press.pdf"
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page(width=432, height=648)
        page.insert_text((55, 110), f"The captain recorded voyage {number} in a notebook.", fontsize=12)
        page.insert_text((10, 550), "Copyright notice repeated in the printing margin.", rotate=90, fontsize=6)
        page.insert_text((15, 620), f"20 original-manuscript.indd {number + 1}", fontsize=6)
        page.insert_text((310, 620), "17/9/15 12:18 pm", fontsize=6)
        for _ in range(15):
            page.draw_rect(pymupdf.Rect(-15, -15, 447, 663), width=.2)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    content = "\n".join(block["text"] for block in all_blocks(result))
    assert result["stats"]["preserved_pages"] == 0
    assert result["stats"]["ocr_pages"] == 0
    assert all(f"voyage {number}" in content for number in range(3))
    assert "Copyright notice" not in content
    assert ".indd" not in content and "12:18" not in content


def test_outlined_title_is_ocr_read_even_when_native_footer_is_long(tmp_path):
    source = tmp_path / "outlined.pdf"
    drawing = pymupdf.open()
    original = drawing.new_page(width=432, height=648)
    original.insert_text((45, 160), "THE SILVER GARDEN", fontsize=26)
    original.insert_text((55, 210), "A story of unexpected journeys", fontsize=14)
    svg = pymupdf.open(stream=original.get_svg_image(text_as_path=True).encode(), filetype="svg")
    doc = pymupdf.open("pdf", svg.convert_to_pdf())
    assert not doc[0].get_text().strip()
    doc[0].insert_textbox(pymupdf.Rect(5, 600, 427, 640),
        "Production proof created for the publishing house. This long native footer must not hide the outlined title from automatic text recognition.", fontsize=6)
    assert len(doc[0].get_text()) > 80
    doc.save(source)
    doc.close()
    svg.close()
    drawing.close()
    result = convert(source, tmp_path / "assets")
    assert result["stats"]["ocr_pages"] == 1
    assert "SILVER GARDEN" in " ".join(block["text"] for block in all_blocks(result))


def test_chronology_year_is_content_not_a_marginal_page_number(tmp_path):
    source = tmp_path / "chronology.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    page.insert_text((55, 42), "Chronology", fontsize=9)
    page.insert_text((365, 42), "22", fontsize=9)
    page.insert_text((55, 80), "1972", fontsize=10)
    page.insert_text((110, 80), "The expedition returns to the harbour.", fontsize=10)
    page.insert_text((55, 120), "1973", fontsize=10)
    page.insert_text((110, 120), "A new journey begins across the sea.", fontsize=10)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    content = " ".join(block["text"] for block in all_blocks(result))
    assert "1972" in content and "1973" in content
    assert "Chronology" not in content
    assert not any(block["text"] == "22" for block in all_blocks(result))


def test_same_size_folios_follow_page_sequence_without_removing_years(tmp_path):
    source = tmp_path / "deep-folios.pdf"
    doc = pymupdf.open()
    for index in range(6):
        page = doc.new_page(width=595, height=842)
        # These folios match the body font and sit at 12%/88% of the paper.
        point = (480, 109) if index % 2 else (294, 749)
        page.insert_text(point, str(index + 1), fontsize=12)
        page.insert_text((55, 109), str(1971 + index), fontsize=12)
        page.insert_text((120, 109), "A dated event belongs in the chronology.", fontsize=12)
        page.insert_text((55, 170), "The traveller recorded the details of another memorable journey.", fontsize=12)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    content = " ".join(block["text"] for block in all_blocks(result))
    assert all(str(year) in content for year in range(1971, 1977))
    assert not any(block["text"] in {str(value) for value in range(1, 7)} for block in all_blocks(result))
    assert not any(str(value) in content.split() for value in range(1, 7))
    assert result["stats"]["preserved_pages"] == 0


def test_contents_entries_do_not_create_chapters_and_multiline_headings_join(tmp_path):
    source = tmp_path / "contents.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((55, 100), "Contents", fontsize=23)
    for number in range(1, 5):
        page.insert_text((55, 145 + number * 24), f"Chapter {number}", fontsize=11)
        page.insert_text((450, 145 + number * 24), str(number * 5), fontsize=11)
    for number in range(1, 3):
        page = doc.new_page()
        page.insert_text((55, 100), f"Chapter {number}", fontsize=23)
        page.insert_text((55, 125), "A journey through the garden", fontsize=23)
        page.insert_textbox(pymupdf.Rect(55, 200, 500, 400),
            "The traveller followed the path. " * 15, fontsize=10)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    assert len(result["chapters"]) == 3
    assert result["chapters"][1]["title"] == "Chapter 1 A journey through the garden"


def test_complex_page_image_excludes_cleaned_printing_footer(tmp_path):
    source = tmp_path / "table.pdf"
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page(width=432, height=648)
        for x in (50, 200, 380):
            page.draw_line((x, 150), (x, 350))
        for y in (150, 250, 350):
            page.draw_line((50, y), (380, y))
        for x, y, value in [(65, 180, "Day"), (215, 180, "Tide"), (65, 280, "Monday"), (215, 280, "High")]:
            page.insert_text((x, y), value, fontsize=12)
        page.insert_text((10, 620), f"print-proof.indd {number}", fontsize=6)
        page.insert_text((310, 620), "17/9/15 12:18 pm", fontsize=6)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    assert result["stats"]["preserved_pages"] == 3
    assert any(warning["code"] == "preserved_margins_cropped" for warning in result["warnings"])
    with Image.open(tmp_path / "assets/page-1.jpg") as image:
        assert image.width > image.height  # Crop encloses the table, not the tall printed page.
    with Image.open(tmp_path / "assets/source-1.jpg") as original:
        assert original.height > original.width  # Source comparison remains uncropped.


def test_multiline_chronology_label_precedes_its_description(tmp_path):
    source = tmp_path / "date-label.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((55, 120), "1957 - 1959\n(September - February)", fontsize=10)
    page.insert_text((200, 120), "Becomes ambassador to the new republic.\nA diplomatic journey begins overseas.", fontsize=10)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    content = " ".join(block["text"] for block in all_blocks(result))
    assert content.index("February") < content.index("Becomes ambassador")


def test_superscript_reference_remains_distinct_when_lines_rejoin(tmp_path):
    source = tmp_path / "reference.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    lead = "The captain"
    right = 55 + pymupdf.get_text_length(lead, fontsize=12)
    page.insert_text((55, 120), lead, fontsize=12)
    page.insert_text((right, 115), "1", fontsize=7)
    page.insert_text((right + 4, 120), " recorded the", fontsize=12)
    page.insert_text((55, 137), "voyage in his notebook.", fontsize=12)
    assert any(span["flags"] & 1 for block in page.get_text("dict")["blocks"] if block["type"] == 0
               for line in block["lines"] for span in line["spans"])
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / "assets")
    content = all_blocks(result)
    reference = [run for block in content for run in block.get("runs", []) if run.get("superscript")]
    assert [run["text"] for run in reference] == ["1"]
    assert "The captain1 recorded the voyage in his notebook." in " ".join(block["text"] for block in content)
    assert all("captain" not in run["text"] and "voyage" not in run["text"] for run in reference)


def outlined_title_with_mark(tmp_path):
    drawing = pymupdf.open()
    page = drawing.new_page(width=500, height=700)
    page.insert_text((60, 145), "THE SILVER GARDEN", fontsize=30)
    page.insert_text((145, 200), "A journey through coastal paths", fontsize=14)
    page.insert_text((180, 300), "Edited by Maya Chen", fontsize=14)
    page.insert_text((135, 595), "NORTH", fontsize=30)
    page.insert_text((245, 579), "STAR", fontsize=12)
    page.insert_text((245, 596), "PRESS", fontsize=12)
    svg = pymupdf.open(stream=page.get_svg_image(text_as_path=True).encode(), filetype="svg")
    doc = pymupdf.open("pdf", svg.convert_to_pdf())
    for _ in range(2):
        page = doc.new_page(width=500, height=700)
        page.insert_textbox(pymupdf.Rect(55, 140, 445, 500),
            "North Star Press publishes stories about journeys and gardens. "
            "The publisher works with writers to preserve every detail of their stories. " * 8, fontsize=11)
    source = tmp_path / "outlined-publisher.pdf"
    doc.save(source)
    doc.close()
    svg.close()
    drawing.close()
    return source


def test_outlined_title_page_wordmark_is_a_source_image_not_a_heading(tmp_path):
    if not Path('.tools/tessdata/eng.traineddata').exists():
        pytest.skip('OCR language data not installed')
    source = outlined_title_with_mark(tmp_path)
    result = convert(source, tmp_path / "assets")
    first = [block for block in all_blocks(result) if block['source_page'] == 1]
    marks = [block for block in first if block.get('image_role') == 'publisher-mark']
    assert len(marks) == 1
    assert marks[0]['type'] == 'image' and marks[0]['alt'].startswith('Publisher logo: ')
    assert not any('NORTH' in block['text'] or 'PRESS' in block['text'] for block in first)
    content = ' '.join(block['text'] for block in first)
    assert 'SILVER GARDEN' in content and 'Maya Chen' in content
    assert result['stats']['preserved_pages'] == 0
    assert 'North Star Press publishes stories' in ' '.join(block['text'] for block in all_blocks(result) if block['source_page'] == 2)
    with Image.open(tmp_path / 'assets' / marks[0]['src']) as image:
        assert image.width > image.height * 3 and image.width >= 600
        assert image.convert('L').getextrema()[0] < 100
    review = next(warning for warning in result['warnings'] if warning['code'] == 'ocr_review')
    assert review['pages'] == [1] and review['severity'] == 'warning'


def test_native_publisher_text_is_not_reclassified_as_a_logo(tmp_path):
    source = tmp_path / 'native-publisher.pdf'
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=700)
    page.insert_text((60, 145), 'THE SILVER GARDEN', fontsize=30)
    page.insert_text((180, 300), 'Edited by Maya Chen', fontsize=14)
    page.insert_text((135, 595), 'NORTH', fontsize=30)
    page.insert_text((245, 579), 'STAR', fontsize=12)
    page.insert_text((245, 596), 'PRESS', fontsize=12)
    doc.save(source)
    doc.close()
    result = convert(source, tmp_path / 'assets')
    assert not any(block.get('image_role') for block in all_blocks(result))
    assert 'NORTH' in ' '.join(block['text'] for block in all_blocks(result))


@pytest.mark.parametrize('mode', ['images-off', 'facsimile'])
def test_title_page_mark_respects_image_and_facsimile_settings(tmp_path, mode):
    if not Path('.tools/tessdata/eng.traineddata').exists():
        pytest.skip('OCR language data not installed')
    source = outlined_title_with_mark(tmp_path)
    settings = {'include_images': False} if mode == 'images-off' else {'mode': 'facsimile'}
    result = convert(source, tmp_path / 'assets', **settings)
    first = [block for block in all_blocks(result) if block['source_page'] == 1]
    assert not any(block.get('image_role') for block in first)
    assert not list((tmp_path / 'assets').glob('publisher-mark-*'))
    if mode == 'images-off':
        marks = [block for block in first if 'NORTH' in block['text']]
        assert len(marks) == 1 and marks[0]['type'] == 'paragraph'
        assert result['stats']['images'] == 0
    else:
        assert len(first) == 1 and first[0]['type'] == 'image'
        assert result['stats']['preserved_pages'] == 3
