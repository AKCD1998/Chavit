"""Publish, resolve and review stock-count workbooks against the issued Excel."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import math
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from openpyxl import load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.views import Selection


ASSET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ORIGIN = "https://paasrtsm-project.onrender.com/api"
CATEGORIES = {"common": "สามัญ", "normal": "ปกติ", "pharmacy": "เภสัช"}
BRANCHES = ("001", "003", "004", "005")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_new(path, content):
    with path.open("xb") as output:
        output.write(content)


def write_json(path, data):
    write_new(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def request(branch, path="", params=None, data=None, page_rows=None):
    import os

    read_key = os.environ.get("SC_STOCKDAY_READ_KEY") if data is None else None
    if read_key:
        headers = {"X-SC-Read-Key": read_key}
    else:
        key_name = f"STOCK_COUNT_{branch}_JOB_SUBMIT_KEY"
        key = os.environ.get(key_name)
        require(key and len(key) >= 32, f"Missing StockDay credential for branch {branch}")
        headers = {"X-Stock-Count-Job-Key": key}
    router = f"stock-count-jobs-{branch}"
    query = f"?{urlencode(params)}" if params else ""
    if data is not None:
        headers.update({"Content-Type": ASSET, "X-Stock-Count-Page-Rows": ",".join(map(str, page_rows))})
    with urlopen(Request(f"{ORIGIN}/{router}/issued-workbooks{path}{query}", data=data, headers=headers),
                 timeout=45) as response:
        return response.read()


def issued_rows(sheet):
    rows = []
    for data in sheet.iter_rows(min_row=3, max_col=7, values_only=True):
        if data[1] is not None:
            require(data[0] == len(rows) + 1, "Printed sequence is not contiguous")
            rows.append(data)
    require(rows and len({(r[1], r[3]) for r in rows}) == len(rows), "Duplicate or missing issued product rows")
    return rows


def printed_page_sizes(pdf, issued):
    import pymupdf

    offset = 0
    sizes = []
    with pymupdf.open(pdf) as doc:
        for page in doc:
            words = page.get_text("words")
            sequences = sorted((y0, int(value)) for x0, y0, x1, _, value, *_ in words
                               if 18 <= x0 < 33 and x1 < 37 and y0 > 79 and value.isascii() and value.isdigit())
            count = len(sequences)
            selected = issued[offset:offset+count]
            codes = [(y, value) for _, y, _, _, value, *_ in
                     page.get_text("words", clip=pymupdf.Rect(37, 79, 79, page.rect.height))]
            barcodes = [(y, value) for _, y, _, _, value, *_ in
                        page.get_text("words", clip=pymupdf.Rect(322, 79, 377, page.rect.height))]
            require(count and len(selected) == count, f"Printed PDF page {page.number+1} row count differs")
            for (y, seq), row in zip(sequences, selected):
                require(seq == row[0] and any(v == row[1] and abs(cy-y) < 5 for cy, v in codes)
                        and any(v == row[3] and abs(by-y) < 5 for by, v in barcodes),
                        f"Printed PDF code or barcode differs at row {seq}")
            sizes.append(count)
            offset += count
    require(offset == len(issued), "Printed PDF and issued Excel differ")
    return sizes


def publish(args):
    book = load_workbook(args.issued, read_only=True)
    require(book.defined_names.get("_SC_LAYOUT_TEST") is None, "A layout TEST workbook cannot be published as an issued document")
    sheet = book[CATEGORIES[args.category]]
    pages = printed_page_sizes(args.print_pdf, issued_rows(sheet))
    run_id = book.defined_names["_SC_RUN"].attr_text.strip('"')
    manifest = json.loads(request(args.branch, params={"runId": run_id, "category": args.category,
                                                       "edition": args.edition}, data=args.issued.read_bytes(),
                                  page_rows=pages))
    require(manifest["sha256"] == digest(args.issued), "StockDay returned a different workbook SHA")
    print(json.dumps(manifest, ensure_ascii=False))


def fetch(args):
    import pymupdf

    with pymupdf.open(args.scan) as pdf:
        page_count = len(pdf)
    selection = {"category": args.category, "edition": args.edition, "cutoff": args.cutoff,
                 "pages": page_count, "rows": args.rows}
    manifest = json.loads(request(args.branch, params=selection))
    expected = manifest["sha256"]
    require(re.fullmatch(r"[0-9a-f]{64}", expected) and manifest["branch"] == args.branch
            and manifest["warehouse"] == "001" and manifest["category"] == args.category
            and manifest["edition"] == args.edition and manifest["rows"] == args.rows
            and datetime.fromisoformat(manifest["cutoff"]).replace(microsecond=0) == datetime.fromisoformat(args.cutoff)
            and len(manifest["pageRows"]) == page_count, "StockDay returned a different printed scope")
    content = request(args.branch, "/" + expected)
    require(sha256(content).hexdigest() == expected, "Downloaded copy differs from the issued SHA")
    write_new(args.issued, content)
    write_json(args.manifest, {**manifest, "scanSha256": digest(args.scan)})
    print(json.dumps(manifest, ensure_ascii=False))


def observations(manifest, source, scan, values):
    require(manifest["scanSha256"] == digest(scan) == values["scanSha256"] and
            manifest["sha256"] == values["issuedSha256"], "Counts are bound to a different scan or workbook")
    pages = [page for page, count in enumerate(manifest["pageRows"], 1) for _ in range(count)]
    provided = values["rows"]
    require(len(provided) == len(pages) == len(source) == manifest["rows"], "Scan rows are missing or extra")
    for expected, record, page in zip(source, provided, pages, strict=True):
        seq, sku, _, barcode, *_ = expected
        scanned_sku, scanned_barcode = record.get("sku"), record.get("barcode")
        require(record["page"] == page and record["sequence"] == seq and (scanned_sku or scanned_barcode)
                and (not scanned_sku or scanned_sku == sku) and (not scanned_barcode or scanned_barcode == barcode),
                f"Printed row identity differs at page {page}, sequence {seq}")
        counts = record["counts"]
        require(len(counts) == 4 and all(value is None or (
            type(value) in (int, float) and math.isfinite(value) and 0 <= value < 10**14 and round(value, 6) == value
        ) for value in counts), f"Invalid numeric H–K at sequence {seq}")


def build(args):
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    require(digest(args.issued) == manifest["sha256"], "The downloaded issue copy changed")
    values = json.loads(args.observations.read_text(encoding="utf-8"))
    book = load_workbook(args.issued)
    label = CATEGORIES[manifest["category"]]
    sheet = book[label]
    source = issued_rows(sheet)
    observations(manifest, source, args.scan, values)
    sheet.freeze_panes = None
    sheet.sheet_view.topLeftCell = None
    sheet.sheet_view.selection = [Selection(activeCell="A3", sqref="A3")]
    sheet.freeze_panes = "A3"
    sheet["L2"]._style = sheet["F2"]._style
    sheet["L2"] = "ผลต่าง H−F"
    sheet.column_dimensions["L"].width = 16
    for operation, color in (("lessThan", "C00000"), ("greaterThan", "005BBB")):
        sheet.conditional_formatting.add(f"L3:L{len(source)+2}",
                                         CellIsRule(operator=operation, formula=["0"], font=Font(color=color)))
    review = book.create_sheet("แถวที่ต้องทวน")
    review.append(["ผลนับ " + label])
    review.append(["ลำดับ", "หน้า PDF", "แถว Excel", "รหัส", "รวม H", "จุดที่ต้องทวน"])
    review.freeze_panes = "A3"
    review.column_dimensions["F"].width = 66
    tally = Counter()
    for record in values["rows"]:
        seq = record["sequence"]
        row = seq + 2
        h, *sub = record["counts"]
        for col, quantity in enumerate([h, *sub], 8):
            sheet.cell(row, col).value = quantity
        variance = sheet.cell(row, 12)
        variance._style = sheet.cell(row, 6)._style
        variance.number_format = "+#,##0.######;-#,##0.######;0"
        variance.value = f'=IF(ISNUMBER(H{row}),H{row}-F{row},"")'
        reasons = [record["note"]] if record.get("note") else []
        subcounts = [value for value in sub if value is not None]
        if h is None:
            tally["blankH"] += 1
            reasons.append("ช่องรวมนับว่างหรืออ่านไม่ชัด")
        else:
            tally["numericH"] += 1
            tally["zeroH"] += h == 0
            tally["sumH"] += h
            if subcounts and abs(h - sum(subcounts)) > 1e-7:
                reasons.append("ยอดรวมต่างจากผลรวมช่องย่อย")
        if reasons:
            for cell in sheet[row][:12]:
                cell.fill = PatternFill("solid", fgColor="FFF2A8")
            review.append([seq, record["page"], row, source[seq-1][1], h, " · ".join(reasons)])
            review.cell(review.max_row, 6).data_type = "s"
            review.cell(review.max_row, 3).hyperlink = f"#'{label}'!H{row}"
            review.cell(review.max_row, 6).alignment = Alignment(wrap_text=True)
            tally["reviewRows"] += 1
    review.auto_filter.ref = f"A2:F{review.max_row}"
    with TemporaryDirectory(dir=args.output.parent) as folder:
        output = Path(folder) / "checked.xlsx"
        book.save(output)
        compare(args.issued, output, manifest)
        write_new(args.output, output.read_bytes())
    print(json.dumps({"rowsAGMatched": len(source), "frozenRows": 2, "frozenColumns": 0,
                      "issuedSha256": manifest["sha256"], "outputSha256": digest(args.output), **tally}))


def compare(issued, output, manifest):
    require(digest(issued) == manifest["sha256"], "Issued SHA changed")
    label = CATEGORIES[manifest["category"]]
    original = load_workbook(issued, read_only=True)[label]
    checked = load_workbook(output)[label]
    require(checked.freeze_panes == "A3" and not checked.sheet_view.pane.xSplit
            and checked.sheet_view.pane.ySplit == 2, "Freeze only the first two rows")
    require(list(original.iter_rows(max_col=7, values_only=True)) ==
            list(checked.iter_rows(max_col=7, values_only=True)) and len(issued_rows(checked)) == manifest["rows"],
            "A–G differs from the issued workbook or a row is missing")
    for index in range(3, manifest["rows"] + 3):
        require(checked[f"L{index}"].value == f'=IF(ISNUMBER(H{index}),H{index}-F{index},"")',
                f"Wrong L formula at row {index}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    publisher, fetcher, builder, verifier = [commands.add_parser(name) for name in ("publish", "fetch", "build", "verify")]
    for command in (publisher, fetcher):
        command.add_argument("--branch", required=True, choices=BRANCHES)
        command.add_argument("--category", required=True, choices=CATEGORIES)
        command.add_argument("--edition", required=True, choices=("full", "catchup"))
    for command in (publisher, fetcher, builder, verifier):
        command.add_argument("--issued", required=True, type=Path)
    publisher.add_argument("--print-pdf", required=True, type=Path)
    for command in (fetcher, builder):
        command.add_argument("--scan", required=True, type=Path)
    for command in (fetcher, builder, verifier):
        command.add_argument("--manifest", required=True, type=Path)
    for command in (builder, verifier):
        command.add_argument("--output", required=True, type=Path)
    fetcher.add_argument("--rows", required=True, type=int)
    fetcher.add_argument("--cutoff", required=True)
    builder.add_argument("--observations", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "verify":
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        compare(args.issued, args.output, manifest)
        print(json.dumps({"rowsAGMatched": manifest["rows"], "frozenRows": 2, "frozenColumns": 0}))
    else:
        {"publish": publish, "fetch": fetch, "build": build}[args.command](args)


if __name__ == "__main__":
    main()
