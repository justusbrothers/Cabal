#!/usr/bin/env python3
"""Lunar Massager — clean up Lunar Distribution comic order CSV exports.

The raw Lunar columns Code, Discount, Total, PO Number, Item Category and
Country of Origin are dropped from the output; they are not required.

Operations (chainable with commas, applied left to right):
  dedupe  Consolidate duplicate lines sharing the same UPC (falling back to
          Title when UPC is missing): sum Qty, keep one line.
  strip   Remove preamble lines so the file starts at the header row
          (Code,Title,Qty,...).
  sort    Sort by Title alphabetically within groups, ordered:
          singles -> bundles -> posters -> TP -> HC. Bundles are titles mentioning
          BUNDLE; posters are titles mentioning POSTER;
          TP/HC are titles containing those words standalone (e.g. "DORC TP VOL 02",
          "... OMNIBUS HC").
  split   Write the bundle / poster / TP / HC groups to separate files next to the
          output file: lunar_<YYYY-MM-DD>_bundles.xlsx, _posters.xlsx, _trades.xlsx,
          _hardcovers.xlsx (or .csv with --format csv), and
          remove them from the main output (which then contains singles only).
          The date comes from an MMDD token in the input filename (e.g. Lunar-1216
          -> 2026-12-16) or, failing that, the most common In-Store Date in the file.

Output format defaults to .xlsx (UPCs stored as text so spreadsheets show every
digit; Qty/money columns are real numbers; styled with openpyxl when installed).
Use --format csv for the plain Lunar-compatible CSV export.

Usage:
  python3 massager.py [DATE] [--input CSV] --op dedupe,strip,sort[,split] [-o output.xlsx]

Pass an order date (YYYY-MM-DD or MMDD) and the script looks for the raw Lunar export in
~/JustUsBrothers/Orders/<date>/ automatically; omit the date for today's order.
"""

import argparse
import csv
import glob
import io
import os
import re
import zipfile

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # optional; falls back to the stdlib writer below
    openpyxl = None

from collections import Counter
from datetime import date, timedelta


# Raw Lunar columns that are not needed downstream; dropped from the output.
DROP_FIELDS = {"Code", "Discount", "Total", "PO Number", "Item Category", "Country of Origin"}


def find_header(lines):
    """Return (preamble_lines, header_index) for a Lunar export.

    Lunar exports may have preamble lines (order number, timestamp, etc.)
    before the real CSV header row. The header starts with 'Code,' or
    'Title,' and contains a Title column; Code is no longer required.
    """
    for i, line in enumerate(lines):
        first = line.split(",", 1)[0].strip().strip('"')
        if first in ("Code", "Title") and "Title" in line:
            return lines[:i], i
    raise SystemExit("ERROR: could not find header row starting with 'Code,' or 'Title,'")


BUNDLE_RE = re.compile(r"\bBUNDLE\b", re.IGNORECASE)
TP_RE = re.compile(r"\bTP\b", re.IGNORECASE)
HC_RE = re.compile(r"\bHC\b", re.IGNORECASE)
POSTER_RE = re.compile(r"POSTER", re.IGNORECASE)


def group_rank(title):
    """Sort group for a title: 0=singles, 1=bundles, 2=posters, 3=TP, 4=HC."""
    if BUNDLE_RE.search(title):
        return 1
    if POSTER_RE.search(title):
        return 2
    if TP_RE.search(title):
        return 3
    if HC_RE.search(title):
        return 4
    return 0


# ---------------------------------------------------------------- operations

def op_dedupe(state):
    """Consolidate duplicate lines by UPC (falling back to Title). Mutates state
    in place; records warnings."""
    preamble, rows, fieldnames = state["preamble"], state["rows"], state["fieldnames"]
    grouped = {}   # key -> merged row dict (insertion-ordered)
    order = []     # keys in first-appearance order

    for idx, row in enumerate(rows):
        upc = (row.get("UPC") or "").strip()
        title = (row.get("Title") or "").strip()
        key = upc or title
        if not key:
            state["warnings"].append(f"line {idx + 1}: missing UPC and Title, kept as-is")
            grouped[("__nokey__", idx)] = dict(row)
            order.append(("__nokey__", idx))
            continue

        qty_raw = (row.get("Qty") or "0").strip()
        try:
            qty = int(qty_raw)
        except ValueError:
            state["warnings"].append(f"line {idx + 1} ({key}): non-integer Qty '{qty_raw}', treated as 0")
            qty = 0

        if key not in grouped:
            merged = dict(row)
            merged["_qty"] = qty
            grouped[key] = merged
            order.append(key)
        else:
            existing = grouped[key]
            for field in fieldnames:
                if field == "Qty":
                    continue  # qty is summed — not compared
                a = (existing.get(field) or "").strip()
                b = (row.get(field) or "").strip()
                if a != b:
                    state["warnings"].append(
                        f"duplicate {key}: field '{field}' differs "
                        f"('{a}' vs '{b}') — kept first value"
                    )
            existing["_qty"] += qty

    total_qty_in = 0
    for row in rows:
        try:
            total_qty_in += int((row.get("Qty") or "0").strip())
        except ValueError:
            pass

    new_rows = []
    for key in order:
        merged = grouped[key]
        qty = merged.pop("_qty", None)
        if qty is not None:
            merged["Qty"] = str(qty)
        new_rows.append({f: merged.get(f, "") for f in fieldnames})

    state["rows"] = new_rows
    state.setdefault("stats", {})["dedupe"] = {
        "lines_in": len(rows),
        "lines_out": len(new_rows),
        "qty_in": total_qty_in,
        "qty_out": sum(int(r.get("Qty") or 0) for r in new_rows if (r.get("Qty") or "").isdigit()),
    }


def op_strip(state):
    """Drop preamble lines so the file starts at the header row."""
    state["preamble"] = []


def op_sort(state):
    """Sort by Title within groups: singles -> posters -> TP -> HC."""
    rows = state["rows"]
    key = lambda r: (group_rank(r.get("Title") or ""), (r.get("Title") or "").upper())
    state["rows"] = sorted(rows, key=key)


def op_split(state):
    """Bucket rows by group for separate output files (written in main()).

    Bundle/poster/TP/HC rows are removed from the main output, which keeps singles only.
    """
    splits = {1: [], 2: [], 3: [], 4: []}  # bundles, posters, TP, HC
    counts = [0] * 5
    for r in state["rows"]:
        rank = group_rank(r.get("Title") or "")
        counts[rank] += 1
        if rank in splits:
            splits[rank].append(r)
    state["splits"] = splits
    state.setdefault("stats", {})["groups"] = counts
    state["rows"] = [r for r in state["rows"] if group_rank(r.get("Title") or "") == 0]


SPLIT_NAMES = {1: "bundles", 2: "posters", 3: "trades", 4: "hardcovers"}
MMDD_RE = re.compile(r"\b(\d{4})\b")


def derive_date(input_path, rows):
    """Return 'YYYY-MM-DD' for the order date.

    Preference: an MMDD token in the input filename (current year unless that
    would be in the past, then next year); otherwise the most common In-Store
    Date among the rows.
    """
    today = date.today()
    base = os.path.splitext(os.path.basename(input_path))[0]
    for m in MMDD_RE.finditer(base):
        token = m.group(1)
        month, day = int(token[:2]), int(token[2:])
        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue
        try:
            d = date(today.year, month, day)
        except ValueError:
            continue
        if d < today:
            d = date(today.year + 1, month, day)
        return d.isoformat()
    counts = Counter((r.get("In-Store Date") or "").strip() for r in rows)
    counts.pop("", None)
    if counts:
        raw = counts.most_common(1)[0][0]
        try:
            from datetime import datetime
            return datetime.strptime(raw, "%m/%d/%Y").date().isoformat()
        except ValueError:
            pass
    raise SystemExit("ERROR: could not derive order date from filename or In-Store Date column")


# ---------------------------------------------------------------- xlsx writer

NUMERIC_FIELDS = {"Qty", "Retail", "Discounted Price"}
COL_WIDTHS = {"Title": 58, "UPC": 20}


def _xml_escape(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;")
             .replace(">", "&gt;").replace('"', "&quot;"))


def _col_letter(idx):
    """0-based column index -> Excel column letters (0->A, 27->AB)."""
    letters = ""
    idx += 1
    while idx:
        idx, rem = divmod(idx - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


HEADER_FILL = "2F5496"   # dark blue header row
BAND_FILL = "EDF2F9"     # light blue banding on alternating rows
MONEY_FIELDS = {"Retail", "Discounted Price"}


def write_xlsx(path, fieldnames, rows):
    """Write a single-sheet .xlsx.

    Uses openpyxl when available (styled: bold header, banded rows, frozen
    pane, autofilter, currency formats); otherwise falls back to the built-in
    minimal stdlib writer. Either way UPCs are stored as text so spreadsheets
    show every digit instead of scientific notation.
    """
    if openpyxl is not None:
        _write_xlsx_openpyxl(path, fieldnames, rows)
    else:
        _write_xlsx_stdlib(path, fieldnames, rows)


def _write_xlsx_openpyxl(path, fieldnames, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Items"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor=HEADER_FILL)
    band_fill = PatternFill("solid", fgColor=BAND_FILL)

    ws.append(fieldnames)
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    text_fields = {"UPC"}
    for r_i, row in enumerate(rows, start=2):
        band = (r_i % 2 == 0)
        for c_i, field in enumerate(fieldnames, start=1):
            val = row.get(field) or ""
            cell = ws.cell(row=r_i, column=c_i)
            if field in NUMERIC_FIELDS and val.strip():
                try:
                    cell.value = float(val)
                except ValueError:
                    cell.value = val
            else:
                cell.value = val
            if field in text_fields:
                cell.number_format = "@"
            elif field in MONEY_FIELDS:
                # Show full precision (Lunar prices can carry 4 decimals, e.g. 1.8953)
                cell.number_format = "#,##0.####"
            elif field == "Qty":
                cell.number_format = "0"
            if band:
                cell.fill = band_fill

    for c_i, field in enumerate(fieldnames, start=1):
        ws.column_dimensions[get_column_letter(c_i)].width = COL_WIDTHS.get(field, 13)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


def _write_xlsx_stdlib(path, fieldnames, rows):
    """Write a single-sheet .xlsx using only the standard library.

    Text fields (including UPCs) are stored as inline strings so long numeric
    values keep every digit when opened in LibreOffice/Excel; Qty and money
    columns are written as real numbers for easy editing. Header row is bold
    and frozen, column widths are set sensibly.
    """
    def text_cell(ref, value, style=0):
        s = f' s="{style}"' if style else ""
        return (f'<c r="{ref}"{s} t="inlineStr">'
                f'<is><t xml:space="preserve">{_xml_escape(value)}</t></is></c>')

    header_cells = "".join(text_cell(f"{_col_letter(i)}1", h, style=1)
                           for i, h in enumerate(fieldnames))
    body = []
    for r_i, row in enumerate(rows, start=2):
        cells = []
        for c_i, field in enumerate(fieldnames):
            ref = f"{_col_letter(c_i)}{r_i}"
            val = (row.get(field) or "")
            if field in NUMERIC_FIELDS and val.strip():
                try:
                    num_repr = repr(float(val))
                    cells.append(f'<c r="{ref}"><v>{num_repr}</v></c>')
                    continue
                except ValueError:
                    pass
            cells.append(text_cell(ref, val))
        body.append(f'<row r="{r_i}">' + "".join(cells) + "</row>")

    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{COL_WIDTHS.get(h, 13)}" customWidth="1"/>'
        for i, h in enumerate(fieldnames))

    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetViews><sheetView workbookViewId="0">'
             '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
             '</sheetView></sheetViews>'
             f'<cols>{cols_xml}</cols>'
             f'<sheetData><row r="1">{header_cells}</row>{"".join(body)}</sheetData>'
             '</worksheet>')

    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                     '</Types>')

    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                 '</Relationships>')

    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Items" sheetId="1" r:id="rId1"/></sheets></workbook>')

    workbook_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                     '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                     '</Relationships>')

    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
              '<borders count="1"><border/></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2">'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
              '</cellXfs></styleSheet>')

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/styles.xml", styles)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)


def write_split_files(state, input_path, out_dir, fieldnames, fmt="xlsx"):
    """Write bundle/poster/TP/HC group files; returns list of (path, count)."""
    splits = state.get("splits") or {}
    date_str = derive_date(input_path, state["rows"])
    ext = ".xlsx" if fmt == "xlsx" else ".csv"
    written = []
    for rank in (1, 2, 3, 4):
        rows = splits.get(rank) or []
        path = os.path.join(out_dir, f"lunar_{date_str}_{SPLIT_NAMES[rank]}{ext}")
        if fmt == "xlsx":
            write_xlsx(path, fieldnames, rows)
        else:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
                writer.writeheader()
                writer.writerows(rows)
        written.append((path, len(rows)))
    return written


OPS = {
    "dedupe": op_dedupe,
    "strip": op_strip,
    "sort": op_sort,
    "split": op_split,
}

# Suffix used for the default output filename when running a full chain.
DEFAULT_SUFFIX = {"dedupe": "-deduped", "strip": "-stripped", "sort": "-sorted", "split": "-split"}


ORDERS_DIR = os.path.expanduser("~/JustUsBrothers/Orders")


def next_wednesday(today=None):
    """The upcoming Wednesday (today itself if today is a Wednesday)."""
    today = today or date.today()
    return today + timedelta(days=(2 - today.weekday()) % 7)


def resolve_input_csv(date_arg=None, input_arg=None):
    """Resolve the raw Lunar export. Explicit --input wins; otherwise look in
    ~/JustUsBrothers/Orders/<date>/ for Lunar-<MMDD>-Master.csv (or any Lunar-*.csv).
    Date defaults to the upcoming Wednesday."""
    if input_arg:
        return input_arg
    d = derive_date_from_token(date_arg) if date_arg else next_wednesday()
    order_dir = os.path.join(ORDERS_DIR, d.isoformat())
    mmdd = d.strftime("%m%d")
    ship_dir = os.path.join(order_dir, "Shipments")
    for pat in (os.path.join(ship_dir, f"Lunar-{mmdd}-Master.csv"),
                os.path.join(ship_dir, "Lunar-*-Master.csv"),
                os.path.join(ship_dir, "Shipment_*.csv"),
                os.path.join(ship_dir, "Lunar-*.csv"),
                os.path.join(order_dir, f"Lunar-{mmdd}-Master.csv"),
                os.path.join(order_dir, "Lunar-*-Master.csv"),
                os.path.join(order_dir, "Shipment_*.csv"),
                os.path.join(order_dir, "Lunar-*.csv")):
        hits = sorted(h for h in glob.glob(pat)
                      if not h.endswith("-cleaned.csv") and "-deduped" not in h
                      and "Previous-Run" not in h)
        if hits:
            return hits[0]
    raise SystemExit(f"ERROR: no raw Lunar export found in {order_dir} — pass --input <path>")


def derive_date_from_token(tok):
    """Parse 'YYYY-MM-DD' or 'MMDD' (current year unless that would be in the past,
    then next year). Returns a date."""
    today = date.today()
    tok = tok.strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", tok)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(\d{2})(\d{2})", tok)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        try:
            d = date(today.year, month, day)
        except ValueError:
            raise SystemExit(f"ERROR: invalid date token '{tok}'")
        return d if d >= today else date(today.year + 1, month, day)
    raise SystemExit(f"ERROR: unrecognized date '{tok}' — use YYYY-MM-DD or MMDD")


def main():
    ap = argparse.ArgumentParser(description="Lunar Massager: clean up Lunar Distribution order CSVs.")
    ap.add_argument("date", nargs="?", default=None,
                    help="Order date: YYYY-MM-DD or MMDD (default: the upcoming Wednesday). Raw export is found in ~/JustUsBrothers/Orders/<date>/")
    ap.add_argument("--op", required=True,
                    help="Comma-separated operations applied in order: " + ",".join(sorted(OPS)))
    ap.add_argument("-o", "--output", help="Output file path (default: <input><suffix>.<format>)")
    ap.add_argument("--format", choices=("xlsx", "csv"), default="xlsx",
                    help="Output format (default: xlsx; UPCs stored as text)")
    ap.add_argument("--input", dest="input_csv", default=None,
                    help="Explicit input CSV path (overrides the date-based lookup)")
    ap.add_argument("--no-csv-companion", action="store_true",
                    help="Skip also writing a plain CSV next to an .xlsx output")
    args = ap.parse_args()
    args.input = resolve_input_csv(args.date, args.input_csv)
    print(f"Using input: {args.input}")

    ops = [o.strip() for o in args.op.split(",") if o.strip()]
    unknown = [o for o in ops if o not in OPS]
    if unknown or not ops:
        raise SystemExit(f"ERROR: unknown operation(s): {unknown or '(none given)'}. Available: {', '.join(sorted(OPS))}")

    with open(args.input, newline="", encoding="utf-8-sig") as fh:
        text = fh.read()

    lines = text.splitlines()
    preamble, header_idx = find_header(lines)

    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    keep = set(f for f in (reader.fieldnames or []) if f not in DROP_FIELDS)
    fieldnames = [f for f in (reader.fieldnames or []) if f not in DROP_FIELDS]
    rows = [{k: v for k, v in r.items() if k in keep} for r in reader]

    state = {"preamble": preamble, "rows": rows, "fieldnames": fieldnames, "warnings": []}
    lines_in = len(rows)
    qty_in = 0
    for row in rows:
        try:
            qty_in += int((row.get("Qty") or "0").strip())
        except ValueError:
            pass

    for op in ops:
        OPS[op](state)

    out_path = args.output
    if not out_path:
        base, _ = os.path.splitext(args.input)
        suffix = DEFAULT_SUFFIX.get(ops[0], "-" + ops[0])
        out_path = f"{base}{suffix}.{args.format}"
    elif args.format == "xlsx" and not out_path.endswith(".xlsx"):
        out_path = os.path.splitext(out_path)[0] + ".xlsx"

    if state["preamble"] and args.format == "xlsx":
        print("WARNING: preamble lines dropped (xlsx has no room for them); add the 'strip' op to silence this")

    def _write_csv(path):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            for line in state["preamble"]:
                fh.write(line + "\n")
            writer = csv.DictWriter(fh, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            writer.writerows(state["rows"])

    companion_csv = None
    if args.format == "xlsx":
        write_xlsx(out_path, fieldnames, state["rows"])
        if not args.no_csv_companion:
            companion_csv = os.path.splitext(out_path)[0] + ".csv"
            _write_csv(companion_csv)
    else:
        _write_csv(out_path)

    print(f"ops={','.join(ops)}")
    d = state.get("stats", {}).get("dedupe")
    if d:
        match = "OK" if d["qty_in"] == d["qty_out"] else "MISMATCH!"
        print(f"dedupe: lines {d['lines_in']} -> {d['lines_out']}, total qty before={d['qty_in']} after={d['qty_out']} ({match})")
    counts = state.get("stats", {}).get("groups")
    if not counts:
        counts = [0] * 5
        for r in state["rows"]:
            counts[group_rank(r.get("Title") or "")] += 1
    print(f"lines_out={len(state['rows'])} (singles={counts[0]}, bundles={counts[1]}, posters={counts[2]}, TP={counts[3]}, HC={counts[4]}), preamble_lines={len(state['preamble'])}")
    if "split" in ops:
        out_dir = os.path.dirname(os.path.abspath(out_path))
        for path, n in write_split_files(state, args.input, out_dir, fieldnames, args.format):
            print(f"wrote {path} ({n} lines)")
    for w in state["warnings"]:
        print(f"WARNING: {w}")
    if companion_csv:
        print(f"wrote {companion_csv} (CSV companion)")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()