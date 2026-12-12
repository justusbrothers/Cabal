#!/usr/bin/env python3
"""
sub_pull_helper.py — ComicGeeks subscription pull-list → Cerebro Excel generator.

Takes a raw ComicGeeks "Pulls-*.csv" export, builds the JSON payload that the
Cerebro web UI sends to /plugin/cabal/cerebro/generate-excel/ (replicating
cabal/static/cabal/js/cerebro/parsers.js grouping logic), POSTs it with an
InvenTree API token, and saves the returned Filtered_Comic_Geeks_Orders.xlsx
plus a markdown report next to the input file.

Usage:
    python3 tools/sub_pull_helper.py <pulls.csv> [-o OUTDIR] [--token TOKEN]

Token resolution order: --token flag, SUB_PULL_TOKEN env var, then
~/.config/weekly-show-banner/config.json ("api_token" key).
"""

import argparse
import csv
import json
import os
import sys
import urllib.request
from datetime import date

CONFIG_PATH = os.path.expanduser("~/.config/weekly-show-banner/config.json")
DEFAULT_BASE_URL = "https://inventree.justusbrothers.shop"


def load_token(cli_token):
    if cli_token:
        return cli_token
    env = os.environ.get("SUB_PULL_TOKEN")
    if env:
        return env
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)["api_token"]
    except (OSError, KeyError, json.JSONDecodeError):
        sys.exit("error: no token found (use --token, SUB_PULL_TOKEN, or config file)")


def load_base_url():
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f).get("base_url", DEFAULT_BASE_URL)
    except (OSError, KeyError, json.JSONDecodeError):
        return DEFAULT_BASE_URL


# ---------------------------------------------------------------------------
# CSV parsing + grouping — faithful port of parsers.js processAndGroupOrders
# ---------------------------------------------------------------------------

def parse_and_group(csv_path):
    lunar_orders = {}   # keyed by Lunar code, insertion ordered
    penguin_orders = {} # keyed by UPC (or comic title if no UPC)
    parsed_customers = {}  # keyed by customer full name

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    for row in rows:
        comic = (row.get("Comic") or "").strip()
        publisher = (row.get("Publisher") or "").strip()
        lunar = (row.get("Lunar") or "").strip()
        upc = (row.get("UPC/ISBN10") or "").strip()
        try:
            qty = int(row.get("Quantity") or 0) or 1
        except ValueError:
            qty = 1
        price = (row.get("Our Price") or "").strip() or "0.00"
        customer = (row.get("Customer") or "").strip() or "Unknown"
        code = (row.get("Customer Code") or "").strip() or "N/A"
        email = (row.get("Customer Email") or "").strip() or "N/A"
        phone = (row.get("Customer Phone") or "").strip() or "N/A"
        foc_date = (row.get("FOC Date") or "").strip() or "N/A"

        if lunar:
            entry = lunar_orders.setdefault(lunar, {
                "comic": comic, "publisher": publisher, "lunar": lunar,
                "qty": 0, "price": price, "focDate": foc_date,
                "checked": True, "customers": {},
            })
        else:
            key = upc or comic
            entry = penguin_orders.setdefault(key, {
                "comic": comic, "publisher": publisher, "upc": upc,
                "qty": 0, "price": price, "focDate": foc_date,
                "checked": True, "customers": {},
            })
        entry["qty"] += qty
        entry["customers"][customer] = entry["customers"].get(customer, 0) + qty

        cust = parsed_customers.setdefault(customer, {
            "info": {"email": email, "phone": phone, "code": code},
            "items": [],
        })
        cust["items"].append({
            "comic": comic, "publisher": publisher, "lunar": lunar,
            "upc": upc, "qty": qty, "price": price, "focDate": foc_date,
            "checked": False,
        })

    return lunar_orders, penguin_orders, parsed_customers


# ---------------------------------------------------------------------------
# POST to Cerebro generate-excel endpoint
# ---------------------------------------------------------------------------

def call_generate_excel(base_url, token, payload):
    url = base_url.rstrip("/") + "/plugin/cabal/cerebro/generate-excel/"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": f"Token {token}",
    })
    with urllib.request.urlopen(req) as resp:
        return resp.read()


# ---------------------------------------------------------------------------
# Markdown report (tools/ convention: ship a report next to data outputs)
# ---------------------------------------------------------------------------

def write_report(outdir, csv_path, lunar_orders, penguin_orders, parsed_customers):
    today = date.today().isoformat()
    lines = [
        f"# Sub Pull Report — {today}",
        "",
        f"- **Input:** `{csv_path}`",
        f"- **Lunar orders:** {len(lunar_orders)} unique codes "
        f"({sum(v['qty'] for v in lunar_orders.values())} qty)",
        f"- **Penguin orders:** {len(penguin_orders)} unique UPCs/titles "
        f"({sum(v['qty'] for v in penguin_orders.values())} qty)",
        f"- **Customers:** {len(parsed_customers)}",
        "",
        "| Customer | Code | Items | Total Qty |",
        "|---|---|---|---|",
    ]
    for name, cust in parsed_customers.items():
        total = sum(i["qty"] for i in cust["items"])
        lines.append(
            f"| {name} | {cust['info']['code']} | {len(cust['items'])} | {total} |"
        )
    lines += ["", "## Lunar Orders", "", "| Qty | Comic | Lunar Code | Customers |", "|---|---|---|---|"]
    for v in lunar_orders.values():
        custs = ", ".join(f"{k} ({q})" for k, q in v["customers"].items())
        lines.append(f"| {v['qty']} | {v['comic']} | {v['lunar']} | {custs} |")
    lines += ["", "## Penguin Orders", "", "| Qty | Comic | UPC/ISBN | Customers |", "|---|---|---|---|"]
    for v in penguin_orders.values():
        custs = ", ".join(f"{k} ({q})" for k, q in v["customers"].items())
        lines.append(f"| {v['qty']} | {v['comic']} | {v['upc'] or '—'} | {custs} |")

    report_path = os.path.join(outdir, f"{today}_subpull-report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return report_path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", help="raw ComicGeeks pulls CSV export")
    ap.add_argument("-o", "--outdir", default=None, help="output directory (default: alongside input)")
    ap.add_argument("--token", default=None, help="InvenTree API token")
    args = ap.parse_args()

    if not os.path.isfile(args.csv):
        sys.exit(f"error: file not found: {args.csv}")
    outdir = args.outdir or os.path.dirname(os.path.abspath(args.csv))
    os.makedirs(outdir, exist_ok=True)

    token = load_token(args.token)
    base_url = load_base_url()

    lunar_orders, penguin_orders, parsed_customers = parse_and_group(args.csv)
    print(f"parsed {args.csv}: {len(lunar_orders)} lunar / "
          f"{len(penguin_orders)} penguin / {len(parsed_customers)} customers")

    payload = {
        "lunarOrders": lunar_orders,
        "penguinOrders": penguin_orders,
        "parsedCustomers": parsed_customers,
    }
    xlsx_bytes = call_generate_excel(base_url, token, payload)
    if not xlsx_bytes.startswith(b"PK"):
        sys.exit(f"error: unexpected response (not an xlsx): {xlsx_bytes[:200]!r}")

    xlsx_path = os.path.join(outdir, "Filtered_Comic_Geeks_Orders.xlsx")
    with open(xlsx_path, "wb") as f:
        f.write(xlsx_bytes)
    report_path = write_report(outdir, args.csv, lunar_orders, penguin_orders, parsed_customers)

    print(f"wrote {xlsx_path} ({len(xlsx_bytes):,} bytes)")
    print(f"wrote {report_path}")


if __name__ == "__main__":
    main()