#!/usr/bin/env python3
"""Penguin Random House delivery-detail massager.

Merges all delivery-detail-*.csv files in a Shipments dir, strips the
delivery preamble (everything above the 'Carton #, Estimated Delivery Date'
header), de-dupes by ISBN summing quantities, and splits out posters /
trades / hardcovers / bundles into separate xlsx files.

Usage:
  python3 penguin_massager.py [--date YYYY-MM-DD|MMDD] [--shipments DIR] [-o OUTDIR]
"""
import argparse, csv, glob, os, re, sys
from datetime import date, timedelta

ORDERS_ROOT = os.path.expanduser("~/JustUsBrothers/Orders")

# ---- classification -------------------------------------------------------
def classify(title: str) -> str:
    t = title.upper()
    if "POSTER" in t:
        return "posters"
    if re.search(r"\bTP\b|TRADE PAPERBACK|\bTP VOL", t):
        return "trades"
    if "HARDCOVER" in t or re.search(r"\bHC\b", t):
        return "hardcovers"
    if "BUNDLE" in t:
        return "bundles"
    return "issues"

# ---- parsing --------------------------------------------------------------
def parse_delivery_file(path):
    """Return list of dicts for the line items after the Carton # header."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    hdr_i = None
    for i, r in enumerate(rows):
        if r and r[0].strip() == "Carton #":
            hdr_i = i
            break
    if hdr_i is None:
        raise ValueError(f"{path}: no 'Carton #' header line found")
    items = []
    for r in rows[hdr_i + 1:]:
        if not any(c.strip() for c in r):
            continue
        items.append({
            "carton": r[0].strip(),
            "eta": r[1].strip(),
            "shipper": r[2].strip(),
            "tracking": r[3].strip(),
            "title": r[4].strip(),
            "author": r[5].strip(),
            "isbn": r[6].strip(),
            "format": r[7].strip(),
            "on_sale": r[8].strip(),
            "carton_qty": r[9].strip(),
            "qty": int(r[10]) if r[10].strip().isdigit() else 1,
        })
    return items

def resolve_shipments_dir(date_str=None):
    if date_str:
        d = normalize_date(date_str)
    else:
        d = next_wednesday()
    cand = os.path.join(ORDERS_ROOT, d, "Shipments")
    if not os.path.isdir(cand):
        sys.exit(f"No Shipments dir at {cand}")
    return cand

def normalize_date(s):
    s = s.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    if re.fullmatch(r"\d{3,4}", s):
        mmdd = s.zfill(4)
        y = date.today().year
        if f"{y}-{mmdd[:2]}-{mmdd[2:]}" < date.today().isoformat():
            y += 1
        return f"{y}-{mmdd[:2]}-{mmdd[2:]}"
    sys.exit(f"Unrecognized date: {s}")

def next_wednesday():
    today = date.today()
    delta = (2 - today.weekday()) % 7  # Wednesday == 2
    if delta == 0 and today.weekday() != 2:
        delta = 7
    return (today + timedelta(days=delta)).isoformat()

# ---- output ---------------------------------------------------------------
def write_xlsx(path, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    headers = ["Title", "Author", "ISBN", "Format", "On Sale", "Qty"]
    ws.append(headers)
    fill = PatternFill("solid", fgColor="1F4E79")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = fill
        c.alignment = Alignment(horizontal="center")
    for r in rows:
        ws.append([r["title"], r["author"], r["isbn"], r["format"], r["on_sale"], r["qty"]])
    # ISBN as text so it never goes scientific
    for row in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        for c in row:
            c.number_format = "@"
    widths = [60, 45, 18, 12, 12, 6]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A2"
    wb.save(path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="order date YYYY-MM-DD or MMDD (default: upcoming Wednesday)")
    ap.add_argument("--shipments", help="explicit Shipments dir")
    ap.add_argument("-o", "--outdir", help="output dir (default: the dated order dir)")
    args = ap.parse_args()

    d = normalize_date(args.date) if args.date else next_wednesday()
    ship_dir = args.shipments or resolve_shipments_dir(args.date)
    # prefer the date embedded in the shipments dir path when it looks like one
    parent = os.path.basename(os.path.dirname(ship_dir))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", parent):
        d = parent
    outdir = args.outdir or os.path.join(ORDERS_ROOT, d)
    os.makedirs(outdir, exist_ok=True)

    files = sorted(glob.glob(os.path.join(ship_dir, "delivery-detail-*.csv")))
    if not files:
        sys.exit(f"No delivery-detail-*.csv in {ship_dir}")

    all_items, seen = [], {}
    for f in files:
        items = parse_delivery_file(f)
        print(f"{os.path.basename(f)}: {len(items)} line items")
        for it in items:
            key = it["isbn"] or it["title"].upper()
            if key in seen:
                seen[key]["qty"] += it["qty"]
            else:
                seen[key] = dict(it)
                all_items.append(seen[key])

    groups = {"issues": [], "posters": [], "trades": [], "hardcovers": [], "bundles": []}
    for it in all_items:
        groups[classify(it["title"])].append(it)

    print(f"\nMerged {len(files)} files -> {len(all_items)} unique items "
          f"(deduped from {sum(len(parse_delivery_file(f)) for f in files)})")
    for g, rows in groups.items():
        if rows:
            print(f"  {g}: {len(rows)} titles / {sum(r['qty'] for r in rows)} units")

    # master cleaned csv + xlsx (issues only)
    def dump_csv(path, rows):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Title", "Author", "ISBN", "Format", "On Sale", "Qty"])
            for r in rows:
                w.writerow([r["title"], r["author"], r["isbn"], r["format"], r["on_sale"], r["qty"]])

    dump_csv(os.path.join(outdir, f"penguin_{d}_cleaned.csv"), groups["issues"])
    write_xlsx(os.path.join(outdir, f"penguin_{d}_cleaned.xlsx"), groups["issues"])
    for g in ("posters", "trades", "hardcovers", "bundles"):
        if groups[g]:
            write_xlsx(os.path.join(outdir, f"penguin_{d}_{g}.xlsx"), groups[g])

    print(f"\nWrote outputs to {outdir}")

if __name__ == "__main__":
    main()
