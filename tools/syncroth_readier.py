#!/usr/bin/env python3
"""
syncroth_readier.py — Build a paste-ready Syncroth IPN list for a show date.

Two sources, combined into one text file:

  1. Vanguard date lookup (regular pulls):
     POST /plugin/cabal/vanguard/api/lookup-since/ with {"lookup_date": "<ISO>"}
     returns every InvenTree part whose report-template parameter matches the
     in-store date. NOTE: the param stores ISO dates — "2026-12-16" works,
     "12/16/2026" does not.

  2. Sub pull list (prefixed lines):
     The "📋 All Assigned IPNs" tab of the generated sub excel
     (<order dir>/Subs/Filtered_Comic_Geeks_Orders.xlsx). Each row's
     "Prefixed IPN" column is already in Syncroth sub syntax: Customer:CB_IPN.

Output (in the order dir /home/b/JustUsBrothers/Orders/<date>/):
  - <date>_syncroth_ipns.txt          paste-ready list for the Syncroth scan form
  - <date>_syncroth-readier-report.md run report

Usage:
    python3 tools/syncroth_readier.py [DATE] [-o OUTDIR] [--sub-excel PATH] [--token TOKEN]

DATE is YYYY-MM-DD (defaults to the upcoming Wednesday).

Token resolution order: --token flag, SYNCROTH_TOKEN env var, then
~/.config/weekly-show-banner/config.json ("api_token" key).
"""

import argparse
import glob
import json
import os
import sys
import urllib.request
from datetime import date, timedelta

CONFIG_PATH = os.path.expanduser("~/.config/weekly-show-banner/config.json")
DEFAULT_BASE_URL = "https://inventree.justusbrothers.shop"
ORDERS_ROOT = "/home/b/JustUsBrothers/Orders"


def load_token(cli_token):
    if cli_token:
        return cli_token
    env = os.environ.get("SYNCROTH_TOKEN")
    if env:
        return env
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)["api_token"]
    except (OSError, KeyError, json.JSONDecodeError):
        sys.exit("error: no token found (use --token, SYNCROTH_TOKEN, or config file)")


def load_base_url():
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f).get("base_url", DEFAULT_BASE_URL)
    except (OSError, KeyError, json.JSONDecodeError):
        return DEFAULT_BASE_URL


def default_wednesday(today=None):
    today = today or date.today()
    days_ahead = (2 - today.weekday()) % 7  # Wednesday = 2
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


# ---------------------------------------------------------------------------
# Source 1 — Vanguard date lookup
# ---------------------------------------------------------------------------

def vanguard_date_lookup(base_url, token, iso_date):
    url = base_url.rstrip("/") + "/plugin/cabal/vanguard/api/lookup-since/"
    body = json.dumps({"lookup_date": iso_date}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": f"Token {token}",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
    except Exception as exc:  # URLError, HTTPError, JSONDecodeError...
        sys.exit(f"error: vanguard lookup-since failed: {exc}")

    if payload.get("status") != "success":
        sys.exit(f"error: vanguard lookup-since returned: {payload.get('message', payload)}")
    return [ipn.strip() for ipn in payload.get("ipns", []) if ipn and ipn.strip()]


# ---------------------------------------------------------------------------
# Source 2 — sub excel "All Assigned IPNs" tab
# ---------------------------------------------------------------------------

def find_sub_excel(order_dir):
    subs_dir = os.path.join(order_dir, "Subs")
    preferred = os.path.join(subs_dir, "Filtered_Comic_Geeks_Orders.xlsx")
    if os.path.isfile(preferred):
        return preferred
    candidates = sorted(glob.glob(os.path.join(subs_dir, "*Comic*Geeks*.xlsx")))
    candidates = [c for c in candidates if not os.path.basename(c).startswith("~$")]
    if candidates:
        return candidates[-1]
    sys.exit(f"error: no sub excel found under {subs_dir} (use --sub-excel)")


def read_assigned_ipns(xlsx_path):
    """Return list of 'Customer:CB_IPN' strings from the All Assigned IPNs tab."""
    try:
        import openpyxl
    except ImportError:
        sys.exit("error: openpyxl is required (pip install openpyxl)")

    wb = openpyxl.load_workbook(xlsx_path, read_only=True)
    sheet = None
    for name in wb.sheetnames:
        if "All Assigned IPNs" in name:
            sheet = wb[name]
            break
    if sheet is None:
        sys.exit(f"error: no 'All Assigned IPNs' tab in {xlsx_path}")

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(h) if h else "" for h in rows[0]]
    try:
        ipn_col = next(i for i, h in enumerate(header) if "IPN" in h.upper())
    except StopIteration:
        sys.exit(f"error: no IPN column in '{sheet.title}' header: {header}")

    prefixed = []
    for row in rows[1:]:
        val = row[ipn_col] if ipn_col < len(row) else None
        if val and str(val).strip():
            prefixed.append(str(val).strip())
    return prefixed


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("date", nargs="?", help="show date YYYY-MM-DD (default: upcoming Wednesday)")
    ap.add_argument("-o", "--outdir", help="output dir (default: <ORDERS_ROOT>/<date>)")
    ap.add_argument("--sub-excel", help="path to sub excel (default: <order dir>/Subs/Filtered_Comic_Geeks_Orders.xlsx)")
    ap.add_argument("--token", help="InvenTree API token")
    args = ap.parse_args()

    if args.date:
        try:
            iso_date = date.fromisoformat(args.date).isoformat()
        except ValueError:
            sys.exit(f"error: date must be YYYY-MM-DD, got '{args.date}'")
    else:
        iso_date = default_wednesday().isoformat()

    order_dir = args.outdir or os.path.join(ORDERS_ROOT, iso_date)
    sub_excel = args.sub_excel or find_sub_excel(order_dir)
    token = load_token(args.token)
    base_url = load_base_url()

    print(f"[1/2] vanguard date lookup for {iso_date} ...")
    regular_ipns = vanguard_date_lookup(base_url, token, iso_date)
    if not regular_ipns:
        sys.exit("error: vanguard returned 0 IPNs — check the date format (must be ISO)")
    print(f"      {len(regular_ipns)} regular-pull IPNs")

    print(f"[2/2] sub excel assigned IPNs from {os.path.basename(sub_excel)} ...")
    sub_lines = read_assigned_ipns(sub_excel)
    if not sub_lines:
        sys.exit("error: no prefixed IPNs found on the All Assigned IPNs tab")
    print(f"      {len(sub_lines)} sub pull lines")

    # De-dupe while preserving order (regulars first, then subs)
    combined = list(dict.fromkeys(regular_ipns + sub_lines))

    os.makedirs(order_dir, exist_ok=True)
    txt_path = os.path.join(order_dir, f"{iso_date}_syncroth_ipns.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(combined) + "\n")

    # Markdown report next to the data output (tools/ convention)
    subs_by_customer = {}
    for line in sub_lines:
        cust = line.split(":", 1)[0] if ":" in line else "(no prefix)"
        subs_by_customer[cust] = subs_by_customer.get(cust, 0) + 1

    report_path = os.path.join(order_dir, f"{iso_date}_syncroth-readier-report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"# Syncroth Readier Report — {iso_date}\n\n")
        f.write(f"Generated by `tools/syncroth_readier.py`.\n\n")
        f.write("## Sources\n\n")
        f.write(f"| Source | Count |\n|--------|-------|\n")
        f.write(f"| Vanguard date lookup (`lookup-since`, {iso_date}) | {len(regular_ipns)} |\n")
        f.write(f"| Sub excel `{os.path.basename(sub_excel)}` → All Assigned IPNs | {len(sub_lines)} |\n")
        f.write(f"| **Combined (de-duped)** | **{len(combined)}** |\n\n")
        f.write("## Sub lines by customer\n\n")
        for cust in sorted(subs_by_customer):
            f.write(f"- {cust}: {subs_by_customer[cust]}\n")
        f.write("\n## Output\n\n")
        f.write(f"- `{txt_path}` — paste into the Syncroth scan form `ipn_list` textarea.\n")

    print(f"\nwrote {txt_path} ({len(combined)} lines)")
    print(f"wrote {report_path}")


if __name__ == "__main__":
    main()