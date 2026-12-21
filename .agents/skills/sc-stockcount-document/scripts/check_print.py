"""Compare the printed identifiers and F in the PDF with the issued XLSX at 005 column positions."""
import argparse
from decimal import Decimal
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree as ET
from openpyxl import load_workbook
from count_workbook import rows_of, require


def validate(workbook, sheet, pdf, layout_test_font=None):
    book = load_workbook(workbook,read_only=True)
    if layout_test_font:
        require(book.defined_names.get("_SC_LAYOUT_TEST") is not None, "A substitute font is permitted only for a marked layout TEST")
    rows = list(rows_of(book[sheet]).values())
    xml = subprocess.check_output(["pdftotext","-bbox","-enc","UTF-8",str(pdf),"-"])
    pages = ET.fromstring(xml).findall(".//{*}page")
    fonts = subprocess.check_output(["pdffonts",str(pdf)]).decode("utf-8","replace")
    expected_font = layout_test_font or "Browallia New"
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
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("workbook",type=Path);p.add_argument("sheet");p.add_argument("pdf",type=Path)
    p.add_argument("--layout-test-font", help="Explicit substitute font for a marked layout TEST only")
    a=p.parse_args()
    c=validate(a.workbook,a.sheet,a.pdf,a.layout_test_font)
    print(f"pages={len(c)} rows={sum(c)} per_page={c} font={a.layout_test_font or 'Browallia New'}")
