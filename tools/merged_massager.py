#!/usr/bin/env python3
"""Merged massager — clean Lunar + Penguin shipments and merge into one set of files.

Cleaning behavior is identical to the individual massagers:
  * Lunar   — strip preamble, dedupe by Code (sum Qty, recalc Total), classify via group_rank
  * Penguin — merge all delivery-detail-*.csv, strip preamble, dedupe by ISBN (sum Qty),
              classify via penguin_massager.classify

Output: five category files written to the dated order directory (the PARENT of
Shipments/, never inside Shipments/):

  <date>_hardcovers.xlsx   (if any)
  <date>_trades.xlsx       (if any)
  <date>_posters.xlsx      (if any)
  <date>_bundles.xlsx      (if any)
  <date>_issues.xlsx       (always — singles from both distributors)

Plus:
  csv/<date>_<category>.csv          same data as the xlsx files, in CSV form
  <date>_massage-report.md           what was done: inputs, de-dupes, per-category listings

Each file merges Lunar and Penguin rows with the Vanguard-parseable schema
(exactly Lunar's raw columns; Penguin ISBNs go into Code + UPC):
  Code | Title | Qty | Retail | Discount | Discounted Price | Total | UPC |
  PO Number | In-Store Date | Item Category | Country of Origin

Usage:
  python3 merged_massager.py [DATE]        # DATE = YYYY-MM-DD or MMDD (default: upcoming Wednesday)
"""

import argparse
import csv
import glob
import io
import os
import re
import sys
from datetime import date, timedelta

# Import sibling modules (massager.py / penguin_massager.py) from this
# directory first; fall back to the skill dir for standalone CLI use.
_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TOOLS_DIR)
SKILL_DIR = "/home/b/.lmstudio/skills/sunday-show-prep"
if os.path.isdir(SKILL_DIR):
    sys.path.append(SKILL_DIR)

import massager as lunar_mod
import penguin_massager as penguin_mod

ORDERS_DIR = os.path.expanduser("~/JustUsBrothers/Orders")

# rank (lunar group_rank) -> output category name; 0 = issues/singles
CATEGORY_BY_RANK = {0: "issues", 1: "bundles", 2: "posters", 3: "trades", 4: "hardcovers"}
# penguin classify() already returns these names directly
CATEGORY_NAMES = ("hardcovers", "trades", "posters", "bundles", "issues")

FIELDNAMES = ["Code", "Title", "Qty", "Retail", "Discount", "Discounted Price",
              "Total", "UPC", "PO Number", "In-Store Date", "Item Category",
              "Country of Origin"]


# ---------------------------------------------------------------- lunar side

def load_lunar_rows(ship_dir):
    """Clean Lunar export exactly like massager.py (strip + dedupe).

    Returns (path, rows, dupes) where dupes is a list of dicts describing each
    Code that appeared on more than one raw line."""
    hits = sorted(h for h in glob.glob(os.path.join(ship_dir, "Shipment_*.csv"))
                  if not h.endswith("-cleaned.csv") and "-deduped" not in h
                  and "Previous-Run" not in h)
    if not hits:
        return None, []
    path = hits[0]

    with open(path, newline="", encoding="utf-8-sig") as fh:
        lines = fh.read().splitlines()
    preamble, header_idx = lunar_mod.find_header(lines)
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    fieldnames = list(reader.fieldnames or [])
    rows = [dict(r) for r in reader]

    state = {"preamble": preamble, "rows": rows, "fieldnames": fieldnames, "warnings": []}

    # capture duplicate Codes BEFORE op_dedupe collapses them
    code_stats = {}
    for r in rows:
        code = (r.get("Code") or "").strip()
        if not code:
            continue
        st = code_stats.setdefault(code, {"code": code, "title": (r.get("Title") or "").strip(),
                                          "lines": 0, "qty_in": 0})
        st["lines"] += 1
        try:
            st["qty_in"] += int((r.get("Qty") or "0").strip() or 0)
        except ValueError:
            pass
    dupes = [st for st in code_stats.values() if st["lines"] > 1]

    lunar_mod.op_strip(state)   # drop preamble (same as 'strip' op)
    lunar_mod.op_dedupe(state)  # dedupe by Code, sum Qty, recalc Total

    for w in state["warnings"]:
        print(f"WARNING (lunar): {w}")
    
    out = []
    for r in state["rows"]:
        rank = lunar_mod.group_rank(r.get("Title") or "")
        out.append({
            "Code": (r.get("Code") or "").strip(),
            "Title": (r.get("Title") or "").strip(),
            "Qty": int((r.get("Qty") or "0").strip() or 0),
            "Retail": (r.get("Retail") or "").strip(),
            "Discount": (r.get("Discount") or "").strip(),
            "Discounted Price": (r.get("Discounted Price") or "").strip(),
            "Total": (r.get("Total") or "").strip(),
            "UPC": (r.get("UPC") or "").strip(),
            "PO Number": (r.get("PO Number") or "").strip(),
            "In-Store Date": (r.get("In-Store Date") or "").strip(),
            "Item Category": (r.get("Item Category") or "").strip(),
            "Country of Origin": (r.get("Country of Origin") or "").strip(),
            "_source": "Lunar",
            "_rank": rank,
        })
    return path, out, dupes


# ---------------------------------------------------------------- penguin side

def load_penguin_rows(ship_dir):
    """Merge + dedupe Penguin delivery files exactly like penguin_massager.py.

    Returns (rows, dupes) where dupes lists ISBNs merged across lines/files."""
    files = sorted(glob.glob(os.path.join(ship_dir, "delivery-detail-*.csv")))
    if not files:
        return [], []

    all_items, seen = [], {}
    dupes = []
    for f in files:
        items = penguin_mod.parse_delivery_file(f)
        print(f"Penguin {os.path.basename(f)}: {len(items)} line items")
        for it in items:
            key = it["isbn"] or it["title"].upper()
            if key in seen:
                extra = it["qty"]
                seen[key]["qty"] += extra
                dupes.append({"key": key, "isbn": it["isbn"], "title": seen[key]["title"],
                              "extra_qty": extra})
            else:
                seen[key] = dict(it)
                all_items.append(seen[key])

    out = []
    for it in all_items:
        cat = penguin_mod.classify(it["title"])
        # ISBN is treated the same as UPC downstream; also used as Code (unique id).
        out.append({
            "Code": it["isbn"],
            "Title": it["title"],
            "Qty": it["qty"],
            "Retail": "",
            "Discount": "",
            "Discounted Price": "",
            "Total": "",
            "UPC": it["isbn"],
            "PO Number": "",
            "In-Store Date": it["on_sale"],
            "Item Category": cat,
            "Country of Origin": "",
            "_source": "Penguin",
            "_category": cat,
        })
    print(f"Penguin merged {len(files)} file(s) -> {len(all_items)} unique items")
    return out, dupes


# ---------------------------------------------------------------- output

NUMERIC_FIELDS = {"Qty", "Retail", "Discount", "Discounted Price", "Total"}
TEXT_FIELDS = {"UPC", "Code"}
COL_WIDTHS = {"Code": 14, "Title": 58, "Qty": 6, "Retail": 10, "Discount": 9,
              "Discounted Price": 14, "Total": 10, "UPC": 16, "PO Number": 12,
              "In-Store Date": 13, "Item Category": 14, "Country of Origin": 15}


def write_xlsx(path, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Items"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="2F5496")
    band_fill = PatternFill("solid", fgColor="EDF2F9")

    ws.append(FIELDNAMES)
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    for r_i, row in enumerate(rows, start=2):
        band = (r_i % 2 == 0)
        for c_i, field in enumerate(FIELDNAMES, start=1):
            val = row.get(field, "")
            cell = ws.cell(row=r_i, column=c_i)
            if field in NUMERIC_FIELDS and str(val).strip():
                try:
                    cell.value = float(val)
                except ValueError:
                    cell.value = val
            else:
                cell.value = val
            if field in TEXT_FIELDS:
                cell.number_format = "@"
            elif field in ("Retail", "Discounted Price", "Total"):
                cell.number_format = "#,##0.00"
            elif field == "Qty":
                cell.number_format = "0"
            if band:
                cell.fill = band_fill

    for c_i, field in enumerate(FIELDNAMES, start=1):
        ws.column_dimensions[get_column_letter(c_i)].width = COL_WIDTHS.get(field, 13)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDNAMES)
        w.writeheader()
        for row in rows:
            w.writerow({f: row.get(f, "") for f in FIELDNAMES})


def md_escape(s):
    return (s or "").replace("|", "\\|")


def write_report_md(path, d, lunar_path, penguin_files, lunar_dupes, penguin_dupes,
                    buckets, written_xlsx, written_csv):
    from datetime import datetime

    lines = []
    ap = lines.append
    ap(f"# Massage Report — {d}")
    ap("")
    ap(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S %Z')}")
    ap("Pipeline: sunday-show-prep merged massager (Lunar + Penguin -> unified category files)")
    ap("")

    # inputs
    ap("## Inputs")
    ap("")
    if lunar_path:
        ap(f"- Lunar: `{os.path.basename(lunar_path)}`")
    else:
        ap("- Lunar: none found")
    for f in penguin_files:
        ap(f"- Penguin: `{os.path.basename(f)}`")
    if not penguin_files:
        ap("- Penguin: none found")
    ap("")

    # de-dupes
    ap("## De-duplication")
    ap("")
    if lunar_dupes:
        ap(f"### Lunar — {len(lunar_dupes)} Code(s) consolidated (Qty summed, Total recalculated)")
        ap("")
        ap("| Code | Title | Lines merged | Qty in |")
        ap("|------|-------|--------------|--------|")
        for st in sorted(lunar_dupes, key=lambda x: x["code"]):
            ap(f"| {md_escape(st['code'])} | {md_escape(st['title'])} | {st['lines']} | {st['qty_in']} |")
    else:
        ap("### Lunar — no duplicates found")
    ap("")
    if penguin_dupes:
        ap(f"### Penguin — {len(penguin_dupes)} line(s) merged into existing ISBNs (Qty summed)")
        ap("")
        ap("| ISBN | Title | Extra qty merged |")
        ap("|------|-------|------------------|")
        for st in penguin_dupes:
            ap(f"| {md_escape(st['isbn'] or '')} | {md_escape(st['title'])} | {st['extra_qty']} |")
    else:
        ap("### Penguin — no duplicates found")
    ap("")

    # category summary
    ap("## Category Summary")
    ap("")
    ap("| Category | Titles | Units | Lunar titles | Penguin titles | Files |")
    ap("|----------|--------|-------|--------------|----------------|-------|")
    for name in CATEGORY_NAMES:
        rows = buckets[name]
        if not rows and name != "issues":
            continue
        units = sum(int(r.get("Qty") or 0) for r in rows)
        n_lunar = sum(1 for r in rows if r["_source"] == "Lunar")
        n_penguin = len(rows) - n_lunar
        files = []
        if name in written_xlsx:
            files.append(f"`{os.path.basename(written_xlsx[name])}`")
        if name in written_csv:
            files.append(f"`csv/{os.path.basename(written_csv[name])}`")
        ap(f"| {name} | {len(rows)} | {units} | {n_lunar} | {n_penguin} | {', '.join(files)} |")
    ap("")

    # item listings for non-issue categories; issues get a count summary
    for name in ("hardcovers", "trades", "posters", "bundles"):
        rows = buckets[name]
        if not rows:
            continue
        units = sum(int(r.get("Qty") or 0) for r in rows)
        ap(f"## {name.capitalize()} ({len(rows)} titles / {units} units)")
        ap("")
        ap("| Source | Code | Title | UPC | Qty | Retail | Discounted Price | Total |")
        ap("|--------|------|-------|-----|-----|--------|------------------|-------|")
        for r in rows:
            ap(f"| {r['_source']} | {md_escape(r['Code'])} | {md_escape(r['Title'])} "
               f"| {r['UPC'] or '—'} | {r['Qty']} "
               f"| {r['Retail'] or '—'} | {r['Discounted Price'] or '—'} | {r['Total'] or '—'} |")
        ap("")

    issue_rows = buckets["issues"]
    i_units = sum(int(r.get("Qty") or 0) for r in issue_rows)
    i_lunar = sum(1 for r in issue_rows if r["_source"] == "Lunar")
    i_penguin = len(issue_rows) - i_lunar
    ap(f"## Issues ({len(issue_rows)} titles / {i_units} units — {i_lunar} Lunar, {i_penguin} Penguin)")
    ap("")
    ap("Full listing in the issues xlsx/csv (too long for this report).")
    ap("")

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def normalize_date(s):
    return penguin_mod.normalize_date(s) if s else penguin_mod.next_wednesday()

def filter_by_target_date(rows, target_date):
    """
    Filter rows by matching the target date in the 'In-Store Date' field.
    
    Returns tuple of (matched_rows, unmatched_rows)
    """
    matched = []
    unmatched = []
    
    for row in rows:
        store_date = row.get('In-Store Date', '').strip()
        if not store_date:
            # If no date, put in unmatched (treat as non-matching)
            unmatched.append(row)
        else:
            # Try to normalize the store date and compare
            try:
                # Handle different formats: MM/DD/YYYY or YYYY-MM-DD
                normalized_store_date = penguin_mod.normalize_date(store_date)
                
                if normalized_store_date == target_date:
                    matched.append(row)
                else:
                    unmatched.append(row)
            except Exception:
                # If date parsing fails, treat as unmatched
                unmatched.append(row)
    
    return matched, unmatched


def main():
    ap = argparse.ArgumentParser(description="Merge Lunar + Penguin cleaned shipments into category files.")
    ap.add_argument("date", nargs="?", default=None,
                    help="Order date: YYYY-MM-DD or MMDD (default: upcoming Wednesday)")
    ap.add_argument("--shipments", help="Explicit Shipments dir (default: <order dir>/Shipments)")
    ap.add_argument("--target-date", help="Target date to filter by for matching records (default: same as order date)")
    ap.add_argument("--output-dir", help="Custom output directory for writing files (default: order directory)")
    args = ap.parse_args()

    d = normalize_date(args.date)
    target_d = normalize_date(args.target_date) if args.target_date else d
    
    order_dir = os.path.join(ORDERS_DIR, d)
    ship_dir = args.shipments or os.path.join(order_dir, "Shipments")
    output_dir = args.output_dir or order_dir
    if not os.path.isdir(ship_dir):
        sys.exit(f"FATAL: no Shipments dir at {ship_dir}")

    lunar_path, lunar_rows, lunar_dupes = load_lunar_rows(ship_dir)
    penguin_rows, penguin_dupes = load_penguin_rows(ship_dir)
    penguin_files = sorted(glob.glob(os.path.join(ship_dir, "delivery-detail-*.csv")))
    if lunar_path is None and not penguin_rows:
        sys.exit(f"FATAL: no Lunar or Penguin raw files found in {ship_dir}")

    # bucket everything by category
    buckets = {name: [] for name in CATEGORY_NAMES}
    for r in lunar_rows:
        buckets[CATEGORY_BY_RANK[r.pop("_rank")]].append(r)
    for r in penguin_rows:
        buckets[r.pop("_category")].append(r)

    # sort each bucket alphabetically by title, then source
    for rows in buckets.values():
        rows.sort(key=lambda r: ((r.get("Title") or "").upper(), r.get("_source") or ""))

    csv_dir = os.path.join(output_dir, "csv")
    os.makedirs(csv_dir, exist_ok=True)

    print(f"\nMerged totals for {d} (target date: {target_d}):")
    written_xlsx, written_csv = {}, {}
    
    # Process each category
    for name in CATEGORY_NAMES:  # hardcovers, trades, posters, bundles, issues
        rows = buckets[name]
        if not rows and name != "issues":
            continue  # only write categories that exist (issues always)
        
        # Filter by target date
        matched_rows, unmatched_rows = filter_by_target_date(rows, target_d)
        
        print(f"Processing {name}: {len(matched_rows)} matched, {len(unmatched_rows)} unmatched")
        
        if name == "issues":
            # Special handling for issues - split by store date when needed
            # First write the matched records normally (but we'll also create unmatched)
            
            # Handle matched rows with potential date splitting
            if len(matched_rows) > 0:
                # Debug: check what store dates are actually present in matched rows
                store_dates = set()
                for row in matched_rows:
                    store_date = row.get("In-Store Date", "")
                    if store_date:
                        store_dates.add(store_date.strip())  # Remove whitespace
                
                # Remove empty store dates
                store_dates.discard("")
                
                print(f"DEBUG: Found {len(matched_rows)} matched rows with store dates: {sorted(store_dates) if store_dates else 'None'}")
                
                if len(store_dates) > 1:
                    print(f"Splitting matched {name} by In-Store Dates: {sorted(store_dates)}")
                    # Create separate files for each store date in matched records
                    for store_date in sorted(store_dates):
                        filtered_rows = [row for row in matched_rows if row.get("In-Store Date", "").strip() == store_date]
                        # Normalize the store date to make it filename-safe
                        safe_store_date = re.sub(r'[\\/:*?"<>|]', '_', store_date)
                        # Further normalize by replacing common date formats with clean versions
                        normalized_safe_date = safe_store_date.replace('/', '-').replace(' ', '_')
                        xlsx_path = os.path.join(output_dir, f"{d}_{normalized_safe_date}_{name}.xlsx")
                        csv_path = os.path.join(csv_dir, f"{d}_{normalized_safe_date}_{name}.csv")
                        write_xlsx(xlsx_path, filtered_rows)
                        write_csv(csv_path, filtered_rows)
                        written_xlsx[f"{normalized_safe_date}_{name}"] = xlsx_path
                        written_csv[f"{normalized_safe_date}_{name}"] = csv_path
                        units = sum(int(r.get("Qty") or 0) for r in filtered_rows)
                        n_lunar = sum(1 for r in filtered_rows if r["_source"] == "Lunar")
                        n_penguin = len(filtered_rows) - n_lunar
                        print(f"  {name} ({store_date}): {len(filtered_rows)} titles / {units} units "
                              f"({n_lunar} Lunar, {n_penguin} Penguin)")
                else:
                    # No split needed for matched rows (only one store date or empty dates)
                    xlsx_path = os.path.join(order_dir, f"{d}_{name}.xlsx")
                    csv_path = os.path.join(csv_dir, f"{d}_{name}.csv")
                    write_xlsx(xlsx_path, matched_rows)
                    write_csv(csv_path, matched_rows)
                    written_xlsx[name] = xlsx_path
                    written_csv[name] = csv_path
                    units = sum(int(r.get("Qty") or 0) for r in matched_rows)
                    n_lunar = sum(1 for r in matched_rows if r["_source"] == "Lunar")
                    n_penguin = len(matched_rows) - n_lunar
                    print(f"  {name} (matched): {len(matched_rows)} titles / {units} units "
                          f"({n_lunar} Lunar, {n_penguin} Penguin)")
            
            # Now handle unmatched records for issues separately
            if len(unmatched_rows) > 0:
                xlsx_path = os.path.join(output_dir, f"{d}_{name}_unmatched.xlsx")
                csv_path = os.path.join(csv_dir, f"{d}_{name}_unmatched.csv")
                write_xlsx(xlsx_path, unmatched_rows)
                write_csv(csv_path, unmatched_rows)
                written_xlsx[f"{name}_unmatched"] = xlsx_path
                written_csv[f"{name}_unmatched"] = csv_path
                units = sum(int(r.get("Qty") or 0) for r in unmatched_rows)
                n_lunar = sum(1 for r in unmatched_rows if r["_source"] == "Lunar")
                n_penguin = len(unmatched_rows) - n_lunar
                print(f"  {name} (unmatched): {len(unmatched_rows)} titles / {units} units "
                      f"({n_lunar} Lunar, {n_penguin} Penguin)")
            
        else:
            # For other categories (hardcovers, trades, posters, bundles), write normally
            # Write matched records first
            xlsx_path = os.path.join(output_dir, f"{d}_{name}.xlsx")
            csv_path = os.path.join(csv_dir, f"{d}_{name}.csv")
            write_xlsx(xlsx_path, matched_rows)
            write_csv(csv_path, matched_rows)
            written_xlsx[name] = xlsx_path
            written_csv[name] = csv_path
            units = sum(int(r.get("Qty") or 0) for r in matched_rows)
            n_lunar = sum(1 for r in matched_rows if r["_source"] == "Lunar")
            n_penguin = len(matched_rows) - n_lunar
            print(f"  {name} (matched): {len(matched_rows)} titles / {units} units "
                  f"({n_lunar} Lunar, {n_penguin} Penguin)")
            
            # Write unmatched records separately
            if len(unmatched_rows) > 0:
                xlsx_path = os.path.join(output_dir, f"{d}_{name}_unmatched.xlsx")
                csv_path = os.path.join(csv_dir, f"{d}_{name}_unmatched.csv")
                write_xlsx(xlsx_path, unmatched_rows)
                write_csv(csv_path, unmatched_rows)
                written_xlsx[f"{name}_unmatched"] = xlsx_path
                written_csv[f"{name}_unmatched"] = csv_path
                units = sum(int(r.get("Qty") or 0) for r in unmatched_rows)
                n_lunar = sum(1 for r in unmatched_rows if r["_source"] == "Lunar")
                n_penguin = len(unmatched_rows) - n_lunar
                print(f"  {name} (unmatched): {len(unmatched_rows)} titles / {units} units "
                      f"({n_lunar} Lunar, {n_penguin} Penguin)")

    report_path = os.path.join(output_dir, f"{d}_massage-report.md")
    write_report_md(report_path, d, lunar_path, penguin_files,
                    lunar_dupes, penguin_dupes, buckets, written_xlsx, written_csv)

    n_written = len(written_xlsx) + len(written_csv) + 1
    print(f"\nWrote {len(written_xlsx)} xlsx + {len(written_csv)} csv + report to {order_dir}")
    print(f"Report: {report_path}")


if __name__ == "__main__":
    main()