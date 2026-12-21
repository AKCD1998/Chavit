"""Build an issued sheet from the approved 005 layout, or stage checked H for its connector."""
import argparse
import hashlib
import json
import math
import os
import subprocess
import tempfile
from copy import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.workbook.defined_name import DefinedName

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "assets/count-005.xlsx"
CATEGORIES = ("สามัญ", "ปกติ", "เภสัช")
THAI_MONTHS = "มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม".split()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def identity(row):
    return row[1], row[3]


def rows_of(sheet):
    result = {}
    seen_skus, seen_bars = set(), set()
    for row in sheet.iter_rows(min_row=3, max_col=11, values_only=True):
        if all(v is None or v == "" for v in row[1:]):  # merged end notes in A
            continue
        sku, bar = identity(row)
        require(all(isinstance(v, str) and v.strip() for v in (sku, bar, row[2], row[4])), f"Invalid identity {sku!r}/{bar!r}")
        require(sku not in seen_skus and bar not in seen_bars, f"Duplicate workbook identity {sku}/{bar}")
        require(isinstance(row[5], (int, float)) and not isinstance(row[5], bool) and math.isfinite(row[5]) and row[5] != 0, f"Invalid F for {sku}")
        seen_skus.add(sku)
        seen_bars.add(bar)
        result[(sku, bar)] = list(row)
    require(result, "No product rows")
    return result


def sort_thai(rows):
    # Use the Thai ICU dictionary, including leading vowels. SKU is the final tie breaker.
    js = """
const fs=require('node:fs');
if(Intl.Collator.supportedLocalesOf(['th']).length!==1) throw Error('Missing Thai ICU');
const cmp=new Intl.Collator('th',{numeric:true}).compare;
const stripped=r=>r[2].trim().replace(/^(สามัญ|ปกติ|เภสัช)(?:\\s+|$)/u,'');
const lang=s=>/^[ก-๛]/u.test(s)?0:/^[A-Za-z]/u.test(s)?1:2;
const a=JSON.parse(fs.readFileSync(0,'utf8'));
a.sort((x,y)=>Number(!x[6])-Number(!y[6]) || cmp(x[6]||'',y[6]||'') ||
 ((x[6]||'')<(y[6]||'')?-1:(x[6]||'')>(y[6]||'')?1:0) ||
 lang(stripped(x))-lang(stripped(y)) || cmp(stripped(x),stripped(y)) ||
 (x[1]<y[1]?-1:x[1]>y[1]?1:0));
process.stdout.write(JSON.stringify(a));
"""
    ret = subprocess.run(["node", "-e", js], input=json.dumps(rows, ensure_ascii=False),
                         capture_output=True, encoding="utf-8", check=True)
    return json.loads(ret.stdout)


def check_issued_layout(book, category):
    """Check the generated sheet against the actual 005 template."""
    require(book.sheetnames == [category], "Expected one issued category sheet")
    sheet = book[category]
    template_book = load_workbook(TEMPLATE)
    try:
        template = template_book.active
        def widths(ws):
            return {i: dim.width for dim in ws.column_dimensions.values()
                    for i in range(dim.min, dim.max+1)}
        require(widths(sheet) == widths(template), "Excel column widths differ from 005")
        require(sheet.freeze_panes == "A3" and sheet.print_title_rows == "$1:$2",
                "Freeze and repeated print rows must be the first two rows only")
        require(sheet.page_setup.orientation == template.page_setup.orientation
                and sheet.page_setup.paperSize == template.page_setup.paperSize
                and sheet.page_setup.scale == template.page_setup.scale
                and sheet.page_margins == template.page_margins, "Excel print setup differs from 005")
        require([c.value for c in sheet[2]] == [c.value for c in template[2]],
                "Issued headers differ from 005")
        require(sheet.row_dimensions[1].height == template.row_dimensions[1].height
                and sheet.row_dimensions[2].height == template.row_dimensions[2].height,
                "Issued header height differs from 005")
        rows = list(rows_of(sheet).values())
        require(sheet.print_area.endswith(f"$A$1:$K${len(rows)+4}"),
                "Print area must include the complete A:K table and concluding notes")
        require([r[1:7] for r in rows] == [r[1:7] for r in sort_thai(rows)],
                "Issued rows do not follow the Thai type/name order")
        for offset, row in enumerate(rows, 1):
            require(row[0] == offset and all(v in (None, "") for v in row[7:]),
                    f"Invalid sequence or nonempty count field for {row[1]}")
            require(sheet.row_dimensions[offset+2].height == template.row_dimensions[3].height,
                    f"Excel data row height differs for {row[1]}")
            for actual, expected in zip(sheet[offset+2], template[3]):
                require(all(copy(getattr(actual, prop)) == copy(getattr(expected, prop))
                            for prop in ("font", "border", "alignment", "fill")),
                        f"Excel style differs from 005 at {actual.coordinate}")
        require(sheet.max_row == len(rows)+4 and all(sheet.cell(len(rows)+i, 1).value for i in (3, 4)),
                "Expected two concluding notes directly after products")
        return {"rows": len(rows), "template_sha256": digest(TEMPLATE), "freeze": sheet.freeze_panes}
    finally:
        template_book.close()


def key_list(path):
    if not path:
        return set()
    pairs = read_json(path)
    require(isinstance(pairs, list) and all(isinstance(x, list) and len(x)==2 and all(isinstance(v,str) for v in x) for x in pairs), "Expected JSON array of [SKU, barcode]")
    keys = {tuple(x) for x in pairs}
    require(len(keys) == len(pairs), "Duplicate approved key")
    return keys


def snapshot_rows(args):
    snap = read_json(args.snapshot)
    require((str(snap["branch_code"]), str(snap["warehouse_code"]), str(snap["sync_run_id"])) ==
            (args.branch, args.warehouse, args.run), "Snapshot scope mismatch")
    captured = datetime.fromisoformat(snap["captured_at"].replace("Z", "+00:00"))
    require(captured.tzinfo is not None, "Snapshot needs timezone")
    local = captured.astimezone(timezone(timedelta(hours=7)))
    require(local.date().isoformat() == args.date, "Snapshot date differs from requested Bangkok cutoff")
    selected = {}
    excluded_review = 0
    for r in snap["rows"]:
        qty = r.get("quantity")
        if qty is not None and Decimal(str(qty)) == 0:
            continue
        publishable = r.get("category") in CATEGORIES and r.get("reviewReasons") == [] and qty is not None
        if args.layout_test and not publishable:
            excluded_review += 1
            continue
        require(publishable, f"Resolve the effective catalogue first: {r.get('productCode')}")
        if r["category"] == args.category:
            k = r["productCode"], r["barcode"]
            require(k not in selected, f"Duplicate snapshot row {k}")
            selected[k] = r
    if args.remaining:
        allowed = key_list(args.remaining)
        require(allowed and allowed <= selected.keys(), "Remaining keys outside the issued scope")
        selected = {k:v for k,v in selected.items() if k in allowed}
    return snap, local, selected, excluded_review


def issue(args):
    snap, cut, selected, excluded_review = snapshot_rows(args)
    ref = load_workbook(args.source, read_only=True)
    transport = load_workbook(args.connector, read_only=True)
    try:
        source = rows_of(ref[args.category])
        native = rows_of(transport[args.category])
    finally:
        ref.close()
        transport.close()
    for key, expected in selected.items():
        row = native.get(key)
        require(row and (row[2],row[4],Decimal(str(row[5]))) ==
                (expected["name"],expected["unit"],Decimal(str(expected["quantity"]))), f"Connector input differs {key}")
    # Source can be the whole category when issuing a verified remainder.
    if args.remaining:
        source = {k:v for k,v in source.items() if k in selected}
    require(source.keys() == selected.keys(), "Issued and snapshot SKU/barcode sets differ")
    blanks = {k for k,r in source.items() if not str(r[6] or "").strip()}
    if not args.layout_test:
        require(key_list(args.allow_blank) == blanks, "Missing or stale blank-subtype approval")
    for k, row in source.items():
        r = selected[k]
        require((row[2], row[4], Decimal(str(row[5]))) == (r["name"], r["unit"], Decimal(str(r["quantity"]))), f"Name/unit/F differs {k}")
        require(all(x is None or x == "" for x in row[7:]), f"Count already present {k}")
        if row[6]: row[6] = str(row[6]).strip()
    rows = sort_thai(list(source.values()))
    w = load_workbook(TEMPLATE)
    for name, value in (("_SC_CONNECTOR_SHA",digest(args.connector)),("_SC_RUN",args.run),("_SC_CUTOFF",cut.isoformat())):
        w.defined_names.add(DefinedName(name, attr_text='"'+value+'"'))
    if args.layout_test:
        w.defined_names.add(DefinedName("_SC_LAYOUT_TEST", attr_text='"true"'))
    sheet = w.active
    sheet.title = args.category
    body_styles = [copy(c._style) for c in sheet[3]]
    note_styles = [copy(sheet.cell(r,1)._style) for r in (4,5)]
    month = datetime.strptime(snap["count_month"], "%Y-%m")
    title = f"บริษัท เอสซีกรุ๊ป (1989) จำกัด  |  สาขา {args.branch}  คลัง {args.warehouse} {args.warehouse_name}  |  {args.category}  |  {THAI_MONTHS[month.month-1]} {month.year+543}"
    sheet['A1'] = ("[TEST] " if args.layout_test else "") + title
    for idx, row in enumerate(rows, 3):
        sheet.row_dimensions[idx].height = sheet.row_dimensions[3].height
        for col, value in enumerate([idx-2, *row[1:7], None, None, None, None], 1):
            cell = sheet.cell(idx, col)
            cell._style = copy(body_styles[col-1])
            cell.value = value
            if isinstance(value, str): cell.data_type = 's'
        dec = Decimal(str(row[5])).normalize()
        if dec.as_tuple().exponent < 0:
            fractional = "0" * -dec.as_tuple().exponent
            sheet.cell(idx,6).number_format = f"#,##0.{fractional};[Red]-#,##0.{fractional};0"
    first_note = len(rows)+3
    for table in sheet.tables.values():
        table.ref = f"A2:K{first_note-1}"
        if table.autoFilter is not None:
            table.autoFilter.ref = table.ref
    for off, msg in enumerate([f"สาขา {args.branch} | คลัง {args.warehouse} {args.warehouse_name} | {len(rows):,} รายการ | จำนวนคือยอดใน Ada • กรอกผลนับในช่องนับ",
                              f"ยอดระบบ ณ {cut.day} {THAI_MONTHS[cut.month-1]} {cut.year+543} เวลา {cut:%H:%M:%S} น."]):
        n = first_note+off
        sheet.row_dimensions[n].height = 31.95
        sheet.cell(n,1)._style = note_styles[off]
        sheet.cell(n,1).value = msg
        sheet.merge_cells(start_row=n, start_column=1, end_row=n, end_column=11)
    sheet.print_area = f"A1:K{first_note+1}"
    sheet.print_title_rows = '1:2'
    return w, {"rows":len(rows),"negatives":sum(r[5]<0 for r in rows),"snapshot":args.run,"cutoff":cut.isoformat(),
               "template_sha256":digest(TEMPLATE),"layout_test":args.layout_test,
               "excluded_review":excluded_review,"blank_subtypes":len(blanks)}


def stage(args):
    checked = rows_of(load_workbook(args.source,read_only=True)[args.category])
    original_book = load_workbook(args.issued,read_only=True)
    require(original_book.defined_names.get("_SC_LAYOUT_TEST") is None, "A layout TEST workbook cannot be staged for a count")
    bound = original_book.defined_names.get("_SC_CONNECTOR_SHA")
    require(bound is not None and bound.attr_text.strip('"')==digest(args.connector), "Use the original connector download bound at issue")
    issued = rows_of(original_book[args.category])
    require(list(issued)==list(checked),"Count file and issued file have different rows or order")
    w = load_workbook(args.connector)
    sheet = w[args.category]
    native = rows_of(sheet)
    require(issued.keys()<=native.keys(), "Issued keys missing from connector template")
    confirmed = {}
    if args.confirmed_h:
        approvals = read_json(args.confirmed_h)
        confirmed = {(a["sku"],a["barcode"]):Decimal(str(a["h"])) for a in approvals}
        require(len(confirmed)==len(approvals), "Duplicate H confirmation")
    held = []
    totals = []
    for k, row in checked.items():
        original, branch = issued[k],native[k]
        require(row[:7]==original[:7] and (row[2],row[4],row[5])==(branch[2],branch[4],branch[5]), f"Issued row or connector reference differs {k}")
        h = row[7]
        part = [n for n in row[8:11] if n is not None and n != ""]
        if h in (None,"","-"):
            require(not part, f"Subcounts present without H {k}")
            held.append(list(k))
            continue
        require(all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>=0 for v in [h,*part]), f"Invalid numeric count {k}")
        h = Decimal(str(h))
        if part and h!=sum(Decimal(str(v)) for v in part):
            require(confirmed.pop(k,None)==h, f"Confirm H against I:K {k}")
        totals.append(h)
    require(not confirmed,"Unused H confirmations")
    require(set(map(tuple,held)) == key_list(args.allow_held), "Review held counts and approve exact keys")
    require(totals, "No confirmed counts")
    sheet.delete_rows(3,sheet.max_row-2)
    for idx, row in enumerate(checked.values(),3):
        for c,v in enumerate([idx-2,*row[1:8]],1):
            cell=sheet.cell(idx,c)
            cell.value=v
            if isinstance(v,str):cell.data_type='s'
    for s in list(w):
        if s != sheet: w.remove(s)
    return w, {"issued_sha256":digest(args.issued),"checked_sha256":digest(args.source),"rows":len(totals),"sumH":str(sum(totals)),"zeroH":totals.count(0),"held":held}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    i=sub.add_parser("issue")
    for key in ("snapshot","branch","warehouse","warehouse-name","run","date","connector"):
        i.add_argument("--"+key, required=True)
    i.add_argument("--remaining")
    i.add_argument("--allow-blank")
    i.add_argument("--layout-test", action="store_true", help="Generate a marked layout sample only, excluding unresolved catalogue rows")
    c=sub.add_parser("check", help="Verify an issued Excel against the 005 template")
    c.add_argument("--category",choices=CATEGORIES,required=True)
    c.add_argument("source",type=Path)
    s=sub.add_parser("stage")
    for name in ("issued","connector"):s.add_argument("--"+name,required=True)
    s.add_argument("--confirmed-h")
    s.add_argument("--allow-held")
    for p in (i,s):
        p.add_argument("--category",choices=CATEGORIES,required=True)
        p.add_argument("source")
        p.add_argument("output",type=Path)
    args=parser.parse_args()
    if args.cmd=="check":
        book=load_workbook(args.source)
        try:
            print(json.dumps(check_issued_layout(book,args.category),ensure_ascii=False))
        finally:
            book.close()
        return
    require(not args.output.exists(), "Choose a new output filename")
    w, summary=(issue if args.cmd=="issue" else stage)(args)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        ready=Path(tmp)/"ready.xlsx"
        w.save(ready)
        saved = load_workbook(ready, read_only=args.cmd!="issue")
        try:
            if args.cmd=="issue":
                check_issued_layout(saved,args.category)
            else:
                rows_of(saved[args.category])
        finally:
            saved.close()
        os.link(ready,args.output)
    print(json.dumps(dict(summary,sha256=digest(args.output)),ensure_ascii=False))


if __name__=="__main__":
    main()
