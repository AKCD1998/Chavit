"""Export the issued 005-layout Excel through LibreOffice using a verified Thai font."""
import argparse
import json
import os
import re
import shutil
import subprocess
from copy import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.properties import PageSetupProperties
import pymupdf
from count_workbook import TEMPLATE, require
from check_print import GRID_005, print_grid, validate

FONT = "Browallia New"
PDF_FALLBACK = "Noto Looped Thai"


def normal_name(value):
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def matched_font(family, env):
    actual = subprocess.check_output(
        ["fc-match", "-f", "%{family}", family], env=env, text=True
    ).strip()
    require(any(normal_name(name) == normal_name(family) for name in actual.split(",")),
            f"Requested font {family!r} unavailable; Fontconfig matched {actual!r}")
    return actual


def export_pdf(soffice, source, work, env):
    result = subprocess.run(
        [soffice, "-env:UserInstallation=" + (work / "profile").as_uri(), "--headless",
         "--convert-to", "pdf:calc_pdf_Export", "--outdir", str(work), str(source.resolve())],
        env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300,
    )
    rendered = work / (source.stem + ".pdf")
    require(result.returncode == 0 and rendered.is_file() and rendered.stat().st_size > 0,
            f"LibreOffice PDF export failed: {result.stderr or result.stdout}")
    return rendered


def calibration_probe(path):
    # A short, synthetic printout measures the installed LibreOffice/font combination.
    book = load_workbook(TEMPLATE)
    sheet = book.active
    for index in range(3, 11):
        sheet.row_dimensions[index].height = sheet.row_dimensions[3].height
        for col, value in enumerate((index-2, "TEST-001", "Calibration", "1234567890123",
                                     "unit", 1, "type"), 1):
            cell = sheet.cell(index, col)
            cell._style = copy(sheet.cell(3, col)._style)
            cell.value = value
        for col in range(8, 12):
            sheet.cell(index, col)._style = copy(sheet.cell(3, col)._style)
    for table in sheet.tables.values():
        table.ref = "A2:K10"
        if table.autoFilter is not None:
            table.autoFilter.ref = table.ref
    sheet.print_area = "A1:K10"
    book.save(path)


def adapt_layout(source, baseline, output, family):
    with pymupdf.open(baseline) as pdf:
        x, y = print_grid(pdf[0])
    require(len(x) == 12 and len(y) >= 6, f"Cannot measure the LibreOffice print grid: {x}, {y}")
    book = load_workbook(source)
    sheet = book.active
    widths = {i: dim.width for dim in sheet.column_dimensions.values()
              for i in range(dim.min, dim.max+1)}
    for i in range(1, 12):
        dim = sheet.column_dimensions[get_column_letter(i)]
        dim.min = dim.max = i
        dim.width = widths[i] * (GRID_005[i]-GRID_005[i-1]) / (x[i]-x[i-1])
    sheet.page_margins.left = GRID_005[0]/72
    sheet.page_margins.top += (79.6-y[2])/72
    sheet.page_margins.bottom = .96
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(autoPageBreaks=False, fitToPage=False)
    products = sum(type(row[0].value) is int for row in sheet.iter_rows())
    for offset in range(42, products, 42):
        sheet.row_breaks.append(Break(id=offset+2))
    # Reserve space for both concluding notes on the last page.
    if products % 42 in (0, 41):
        sheet.row_breaks.append(Break(id=products-2+2))
    pitch = y[4]-y[3]
    font_path = subprocess.check_output(
        ["fc-match", "-f", "%{file}", family], text=True
    ).strip()
    subtype_font = pymupdf.Font(fontfile=font_path)
    subtype_width = GRID_005[7]-GRID_005[6]
    for row in sheet.iter_rows():
        is_product = type(row[0].value) is int
        if is_product:
            sheet.row_dimensions[row[0].row].height *= 16.32/pitch
        for cell in row:
            if cell.value is None or cell.font.name != FONT:
                continue
            font = copy(cell.font)
            font.name = family
            if is_product and cell.column in (1, 3, 7):
                font.sz = 19
            if is_product and cell.column == 7:
                # Allow two Thai lines within the fixed 005 row height.
                if subtype_font.text_length(str(cell.value), fontsize=19*.32) > subtype_width-2:
                    font.sz = 14
            cell.font = font
            if is_product and cell.column == 7:
                alignment = copy(cell.alignment)
                alignment.wrap_text = True
                cell.alignment = alignment
    book.save(output)


def render(workbook, output, layout_test_font=None, pdf_font=None):
    require(workbook.is_file(), "Issued Excel is missing")
    require(output.suffix.lower() == ".pdf" and not output.exists(), "Choose a new PDF filename")
    require(not (layout_test_font and pdf_font), "Choose one PDF font mode")
    book = load_workbook(workbook, read_only=True)
    try:
        sheet = book.active.title
        if layout_test_font:
            require(book.defined_names.get("_SC_LAYOUT_TEST") is not None,
                    "A substitute font is permitted only for a marked layout TEST")
    finally:
        book.close()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    require(soffice, "LibreOffice is missing")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as path:
        work = Path(path).resolve()
        env = os.environ.copy()
        family = layout_test_font or pdf_font
        if not family:
            try:
                matched_font(FONT, env)
                family = FONT
            except ValueError:
                family = PDF_FALLBACK
        require(layout_test_font or family in (FONT, PDF_FALLBACK), "Unapproved PDF font")
        actual = matched_font(family, env)
        if family != FONT:
            # Keep the supplied Excel unchanged; substitution is local to this render.
            config = ET.Element("fontconfig")
            ET.SubElement(config, "include", {"ignore_missing": "no"}).text = "/etc/fonts/fonts.conf"
            match = ET.SubElement(config, "match", {"target": "pattern"})
            test = ET.SubElement(match, "test", {"name": "family", "qual": "any"})
            ET.SubElement(test, "string").text = FONT
            edit = ET.SubElement(match, "edit", {"name": "family", "mode": "prepend", "binding": "strong"})
            ET.SubElement(edit, "string").text = family
            config_path = work / "fonts.conf"
            config_path.write_bytes(b'<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
                                    + ET.tostring(config, encoding="utf-8"))
            env["FONTCONFIG_FILE"] = str(config_path)
            matched = subprocess.check_output(["fc-match", "-f", "%{family}", FONT],
                                             env=env, text=True).strip()
            require(any(normal_name(name) == normal_name(family) for name in matched.split(",")),
                    f"Unable to apply requested font substitution: {matched}")
            probe = work / "calibration.xlsx"
            calibration_probe(probe)
            baseline = export_pdf(soffice, probe, work, env)
            render_copy = work / "render-copy.xlsx"
            adapt_layout(workbook, baseline, render_copy, family)
            rendered = export_pdf(soffice, render_copy, work, env)
        else:
            rendered = export_pdf(soffice, workbook, work, env)
        counts = validate(workbook, sheet, rendered, layout_test_font, family if not layout_test_font else None)
        with output.open("xb") as dest:
            with rendered.open("rb") as source:
                shutil.copyfileobj(source, dest)
    return {"pdf": str(output), "font": actual, "pdf_font": family, "layout_test_font": layout_test_font,
            "pages": len(counts), "rows": sum(counts), "per_page": counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--layout-test-font", help="Explicit substitute font for a marked layout TEST only")
    parser.add_argument("--pdf-font", choices=(FONT, PDF_FALLBACK), help="Use an approved PDF font")
    args = parser.parse_args()
    print(json.dumps(render(args.workbook, args.pdf, args.layout_test_font, args.pdf_font), ensure_ascii=False))
