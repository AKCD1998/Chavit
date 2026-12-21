"""Compare the printed identifiers and F in the PDF with the issued XLSX at 005 column positions."""
import argparse
from itertools import groupby
from bisect import bisect_right
from decimal import Decimal
from pathlib import Path
import re
import subprocess
import unicodedata
from xml.etree import ElementTree as ET
import pymupdf
from openpyxl import load_workbook
from count_workbook import rows_of, require

GRID_005 = (18.7, 36.2, 78.65, 322.1, 376.95, 403.6, 434.2, 479.15,
            511.5, 528.9, 546.65, 564.4)


def print_grid(page):
    xs, ys = set(), set()
    for path in page.get_drawings():
        for item in path["items"]:
            if item[0] == "l":
                _, a, b = item
                if abs(a.x-b.x) < .05 and abs(a.y-b.y) > 8:
                    xs.add(round(a.x, 2))
                if abs(a.y-b.y) < .05 and abs(a.x-b.x) > 100:
                    ys.add(round(a.y, 2))
    return sorted(xs), sorted(ys)


def normalized_text(value):
    return "".join(unicodedata.normalize("NFKD", str(value or "")).split())


def text_in_cell(words):
    # The same Thai line can have slightly different glyph bounds for digits.
    lines = []
    for word in sorted(words, key=lambda w: (w[1]+w[3])/2):
        middle = (word[1]+word[3])/2
        if not lines or middle-lines[-1][0] > 2.2:
            lines.append((middle, []))
        lines[-1][1].append(word)
    return normalized_text("".join(w[4] for _, line in lines
                                   for w in sorted(line, key=lambda w: w[0])))


def text_runs_by_grid_cell(page, boundaries):
    # A PDF text extractor can merge touching barcode and unit into one word.
    # Split the original character stream at the measured cell boundary.
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                def column(char):
                    left, _, right, _ = char["bbox"]
                    return bisect_right(boundaries, (left+right)/2)
                for _, group in groupby(span["chars"], column):
                    chars = list(group)
                    left, top, right, bottom = zip(*(char["bbox"] for char in chars))
                    yield (min(left), min(top), max(right), max(bottom),
                           "".join(char["c"] for char in chars))


def validate_calibrated_layout(pdf, rows, counts, notes):
    with pymupdf.open(pdf) as doc:
        require(len(doc) == len(counts), "PDF parser page counts disagree")
        offset = 0
        for page, count in zip(doc, counts):
            number = page.number+1
            x, y = print_grid(page)
            require(len(x) == len(GRID_005) and max(abs(a-b) for a,b in zip(x,GRID_005)) <= .5,
                    f"Page {number}: 005 grid positions differ: {x}")
            require(len(y) >= count+3 and abs(y[2]-79.6) <= .5,
                    f"Page {number}: incorrect header or row grid")
            require(count <= 42 and all(abs(y[i+1]-y[i]-16.32) <= .25 for i in range(2, count+2)),
                    f"Page {number}: row pitch or page capacity differs from 005")
            h_edges = set()
            for path in page.get_drawings():
                if path["width"] is None or path["width"] < .7:
                    continue
                for item in path["items"]:
                    if item[0] == "l" and abs(item[1].x-item[2].x) < .05:
                        for boundary in (7, 8):
                            if abs(item[1].x-GRID_005[boundary]) <= .5:
                                h_edges.add(boundary)
            require(h_edges == {7,8}, f"Page {number}: missing thick H borders")
            words = list(text_runs_by_grid_cell(page, x))
            for index in range(count):
                row = rows[offset+index]
                top,bottom = y[index+2:index+4]
                row_words = [w for w in words if top < (w[1]+w[3])/2 < bottom]
                for col in (2, 4, 6):
                    cell_words = [w for w in row_words if x[col] <= (w[0]+w[2])/2 < x[col+1]]
                    require(text_in_cell(cell_words) == normalized_text(row[col]),
                            f"Page {number}: printed column {chr(65+col)} differs for {row[1]}")
                require(not any(x[7] <= (w[0]+w[2])/2 < x[-1] for w in row_words),
                        f"Page {number}: printed count field unexpectedly occupied for {row[1]}")
            offset += count
            if number == len(doc):
                footer = text_in_cell([w for w in words if (w[1]+w[3])/2 > y[count+2]])
                for note in notes:
                    require(normalized_text(note) in footer, "Missing or truncated final note")


def validate(workbook, sheet, pdf, layout_test_font=None, pdf_font=None):
    book = load_workbook(workbook,read_only=True)
    if layout_test_font:
        require(book.defined_names.get("_SC_LAYOUT_TEST") is not None, "A substitute font is permitted only for a marked layout TEST")
    rows = list(rows_of(book[sheet]).values())
    notes = [book[sheet].cell(len(rows)+i, 1).value for i in (3, 4)]
    book.close()
    xml = subprocess.check_output(["pdftotext","-bbox","-enc","UTF-8",str(pdf),"-"])
    pages = ET.fromstring(xml).findall(".//{*}page")
    fonts = subprocess.check_output(["pdffonts",str(pdf)]).decode("utf-8","replace")
    expected_font = layout_test_font or pdf_font or "Browallia New"
    if not layout_test_font:
        require(expected_font in ("Browallia New", "Noto Looped Thai"), "Unapproved PDF font")
    normalized = lambda value: re.sub(r"[^a-z0-9]", "", value.casefold())
    require(normalized(expected_font) in normalized(fonts), f"Expected {expected_font} font missing in PDF")
    counts = []
    offset = 0
    for n,page in enumerate(pages,1):
        width,height = float(page.get("width")),float(page.get("height"))
        require(abs(width-595)<2 and abs(height-842)<2,f"Page {n}: expected A4 portrait")
        words=[(w.text or "",(float(w.get("xMin"))+float(w.get("xMax")))/2,
                (float(w.get("yMin"))+float(w.get("yMax")))/2) for w in page.findall(".//{*}word")]
        head=[(x,y) for t,x,y in words if t=="BARCODE" and y<115]
        require(len(head)==1,f"Page {n}: missing repeated header")
        dx=head[0][0]-350
        require(abs(dx)<12,f"Page {n}: column D shifted from the 005 layout")
        def column(left,right):
            return sorted([(t,y) for t,x,y in words if left+dx<=x<=right+dx and head[0][1]+6<y<height-40],key=lambda v:v[1])
        codes=column(38,79)
        bars=column(320,380)
        amounts=column(405,434)
        count=0
        for seq,y in column(18,37):
            if not seq.isascii() or not seq.replace(",","").isdigit(): continue
            require(offset<len(rows) and int(seq.replace(",",""))==offset+1,f"Page {n}: unexpected or duplicated line {seq}")
            r=rows[offset]
            require(any(t==r[3] and abs(yy-y)<5 for t,yy in bars),f"Page {n}: barcode {r[3]}")
            require(any(t==r[1] and abs(yy-y)<5 for t,yy in codes),f"Page {n}: SKU {r[1]}")
            matched=[t for t,yy in amounts if abs(yy-y)<5 and re.fullmatch(r"-?[\d,]+(?:\.\d+)?",t)]
            require(len(matched)==1 and Decimal(matched[0].replace(",",""))==Decimal(str(r[5])),f"Page {n}: F for {r[1]}")
            offset+=1
            count+=1
        require(count>0,f"Page {n}: no expected products or notes-only page")
        counts.append(count)
    require(offset==len(rows),f"PDF rows matched {offset}/{len(rows)}")
    if expected_font != "Browallia New":
        validate_calibrated_layout(pdf, rows, counts, notes)
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("workbook",type=Path);p.add_argument("sheet");p.add_argument("pdf",type=Path)
    p.add_argument("--layout-test-font", help="Explicit substitute font for a marked layout TEST only")
    p.add_argument("--pdf-font", choices=("Browallia New", "Noto Looped Thai"), help="Verify the approved PDF print font")
    a=p.parse_args()
    require(not (a.layout_test_font and a.pdf_font), "Choose one PDF font verification mode")
    c=validate(a.workbook,a.sheet,a.pdf,a.layout_test_font,a.pdf_font)
    print(f"pages={len(c)} rows={sum(c)} per_page={c} font={a.layout_test_font or a.pdf_font or 'Browallia New'}")
