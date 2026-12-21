"""Export the issued 005-layout Excel through LibreOffice using a verified Thai font."""
import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from openpyxl import load_workbook
from count_workbook import require

FONT = "Browallia New"


def normal_name(value):
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def matched_font(family, env):
    actual = subprocess.check_output(
        ["fc-match", "-f", "%{family}", family], env=env, text=True
    ).strip()
    require(any(normal_name(name) == normal_name(family) for name in actual.split(",")),
            f"Requested font {family!r} unavailable; Fontconfig matched {actual!r}")
    return actual


def render(workbook, output, layout_test_font):
    require(workbook.is_file(), "Issued Excel is missing")
    require(output.suffix.lower() == ".pdf" and not output.exists(), "Choose a new PDF filename")
    book = load_workbook(workbook, read_only=True)
    try:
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
        if layout_test_font:
            matched_font(layout_test_font, env)
            # Keep the supplied Excel unchanged; substitution is local to this render.
            config = ET.Element("fontconfig")
            ET.SubElement(config, "include", {"ignore_missing": "no"}).text = "/etc/fonts/fonts.conf"
            match = ET.SubElement(config, "match", {"target": "pattern"})
            test = ET.SubElement(match, "test", {"name": "family", "qual": "any"})
            ET.SubElement(test, "string").text = FONT
            edit = ET.SubElement(match, "edit", {"name": "family", "mode": "prepend", "binding": "strong"})
            ET.SubElement(edit, "string").text = layout_test_font
            config_path = work / "fonts.conf"
            config_path.write_bytes(b'<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
                                    + ET.tostring(config, encoding="utf-8"))
            env["FONTCONFIG_FILE"] = str(config_path)
            actual = subprocess.check_output(["fc-match", "-f", "%{family}", FONT],
                                             env=env, text=True).strip()
            require(any(normal_name(name) == normal_name(layout_test_font) for name in actual.split(",")),
                    f"Unable to apply requested TEST font substitution: {actual}")
        else:
            actual = matched_font(FONT, env)
        result = subprocess.run(
            [soffice, "-env:UserInstallation=" + (work / "profile").as_uri(), "--headless",
             "--convert-to", "pdf:calc_pdf_Export", "--outdir", str(work), str(workbook.resolve())],
            env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300,
        )
        rendered = work / (workbook.stem + ".pdf")
        require(result.returncode == 0 and rendered.is_file() and rendered.stat().st_size > 0,
                f"LibreOffice PDF export failed: {result.stderr or result.stdout}")
        with output.open("xb") as dest:
            with rendered.open("rb") as source:
                shutil.copyfileobj(source, dest)
    return {"pdf": str(output), "font": actual, "layout_test_font": layout_test_font}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--layout-test-font", help="Explicit substitute font for a marked layout TEST only")
    args = parser.parse_args()
    print(json.dumps(render(args.workbook, args.pdf, args.layout_test_font), ensure_ascii=False))
