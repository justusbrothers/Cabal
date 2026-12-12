#!/usr/bin/env python3
"""Penguin Insert Check — verify that all IPNs from a Penguin dry-run manifest were inserted into InvenTree.

Compares the dry-run report against the Vanguard API (using minutes-based added_since) and reports
missing, extra, or mismatched items. Outputs both console summary and markdown report next to the manifest.
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys
from pathlib import Path

try:
    import openpyxl
except ImportError:
    print("ERROR: openpyxl is required. Install with:")
    print('  uv pip install --python /usr/bin/python3.14 --target "$HOME/.local/lib/python3.14/site-packages" openpyxl')
    sys.exit(1)

try:
    import requests
except ImportError:
    print("ERROR: requests is required. Install with:")
    print('  uv pip install --python /usr/bin/python3.14 --target "$HOME/.local/lib/python3.14/site-packages" requests')
    sys.exit(1)


def parse_date_arg(date_str):
    """Parse YYYY-MM-DD or MMDD format, defaulting to upcoming Wednesday."""
    if not date_str:
        # Default to upcoming Wednesday
        today = datetime.date.today()
        days_until_wednesday = (2 - today.weekday()) % 7
        if days_until_wednesday == 0 and today.weekday() != 2:
            days_until_wednesday = 7
        return today + datetime.timedelta(days=days_until_wednesday)
    
    date_str = date_str.strip()
    
    # Try YYYY-MM-DD
    try:
        return datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        pass
    
    # Try MMDD (current year unless that would be in the past)
    if len(date_str) == 4 and date_str.isdigit():
        month = int(date_str[:2])
        day = int(date_str[2:])
        year = datetime.date.today().year
        try:
            candidate = datetime.date(year, month, day)
            # If that's in the past, use next year
            if candidate < datetime.date.today():
                candidate = datetime.date(year + 1, month, day)
            return candidate
        except ValueError:
            pass
    
    print(f"ERROR: Could not parse date '{date_str}'. Use YYYY-MM-DD or MMDD format.")
    sys.exit(1)


def is_penguin_report(report_path):
    """Check if a report contains Penguin-style IPNs (ISBNs, not CB_ prefix)."""
    try:
        wb = openpyxl.load_workbook(report_path, data_only=True, read_only=True)
        sheet_name = None
        for name in ["Simulated Inserted", "Inserted"]:
            if name in wb.sheetnames:
                sheet_name = name
                break
        
        if not sheet_name:
            return False
        
        ws = wb[sheet_name]
        headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        ipn_col = None
        for i, h in enumerate(headers):
            if h and "ipn" in str(h).lower():
                ipn_col = i
                break
        
        if ipn_col is None:
            return False
        
        # Check first few rows — Penguin uses ISBNs (digits), not CB_ prefixes
        count = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[ipn_col]:
                ipn_str = str(row[ipn_col]).strip()
                # If it starts with digits and is long enough to be an ISBN, it's Penguin
                if ipn_str.isdigit() and len(ipn_str) >= 10:
                    return True
            count += 1
            if count >= 5:
                break
        
        return False
    except Exception:
        return False


def find_latest_penguin_dryrun_report(order_date):
    """Find the latest Penguin dry-run report in ~/JustUsBrothers/Orders/<date>/."""
    orders_dir = Path.home() / "JustUsBrothers" / "Orders" / order_date.strftime("%Y-%m-%d")
    
    if not orders_dir.exists():
        print(f"ERROR: Orders directory not found: {orders_dir}")
        sys.exit(1)
    
    # Search for dry-run reports in the date dir and subdirectories (run1, run2, etc.)
    patterns = [
        str(orders_dir / "Batch_Ingestion_DryRun_Report_*.xlsx"),
        str(orders_dir / "run*" / "Batch_Ingestion_DryRun_Report_*.xlsx"),
    ]
    
    candidates = []
    for pattern in patterns:
        candidates.extend(glob.glob(pattern))
    
    if not candidates:
        print(f"ERROR: No dry-run reports found in {orders_dir}")
        sys.exit(1)
    
    # Filter to only Penguin reports (those with ISBN IPNs, not CB_)
    penguin_reports = [p for p in candidates if is_penguin_report(p)]
    
    if not penguin_reports:
        print(f"WARNING: No Penguin-specific dry-run reports found. Using all reports.")
        penguin_reports = candidates
    
    # Sort by file size descending, then by filename timestamp as tiebreaker
    def report_sort_key(path):
        size = os.path.getsize(path)
        name = Path(path).name
        ts_match = re.search(r'(\d{14})', name)
        ts = int(ts_match.group(1)) if ts_match else 0
        return (-size, -ts)  # Negative for descending order
    
    penguin_reports.sort(key=report_sort_key)
    
    if len(penguin_reports) > 1:
        print(f"Note: Found {len(penguin_reports)} dry-run reports. Using largest (likely Penguin): {Path(penguin_reports[0]).name}")
    
    return penguin_reports[0]


def load_env_token():
    """Load INVENTREE_API_TOKEN from .env file."""
    env_path = Path.home() / "Sites" / "justusbrothers.shop" / ".env"
    if not env_path.exists():
        return None
    
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line.startswith("INVENTREE_API_TOKEN="):
                # Handle both KEY=value and export KEY=value
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                return value
    
    return None


def read_dryrun_report(report_path):
    """Extract IPNs, Store Dates, Part Names, and UPCs from the dry-run report."""
    wb = openpyxl.load_workbook(report_path, data_only=True)
    
    # Try "Simulated Inserted" first (dry run), then "Inserted" (live run)
    sheet_name = None
    for name in ["Simulated Inserted", "Inserted"]:
        if name in wb.sheetnames:
            sheet_name = name
            break
    
    if not sheet_name:
        print(f"ERROR: Could not find 'Simulated Inserted' or 'Inserted' sheet in {report_path}")
        sys.exit(1)
    
    ws = wb[sheet_name]
    
    # Read headers
    headers = [cell.value for cell in ws[1]]
    
    # Find column indices (case-insensitive)
    ipn_col = None
    store_date_col = None
    part_name_col = None
    upc_col = None
    
    for i, h in enumerate(headers):
        if h is None:
            continue
        h_lower = str(h).lower()
        if "ipn" in h_lower:
            ipn_col = i
        elif "store date" in h_lower:
            store_date_col = i
        elif "part name" in h_lower:
            part_name_col = i
        elif "upc" in h_lower or "isbn" in h_lower or "barcode" in h_lower:
            upc_col = i
    
    if ipn_col is None:
        print(f"ERROR: Could not find 'IPN' column in {sheet_name} sheet")
        sys.exit(1)
    
    # Extract data
    items = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[ipn_col] is None or str(row[ipn_col]).strip() == "":
            continue
        
        item = {
            "ipn": str(row[ipn_col]).strip(),
            "store_date": str(row[store_date_col]).strip() if store_date_col is not None and row[store_date_col] else "",
            "part_name": str(row[part_name_col]).strip() if part_name_col is not None and row[part_name_col] else "",
            "upc": str(row[upc_col]).strip() if upc_col is not None and row[upc_col] else "",
        }
        items.append(item)
    
    return items


def query_vanguard_api(api_url, token, lookup_date, added_since=""):
    """Query the Vanguard API for IPNs with the given In Stock Date.
    
    Args:
        api_url: The Vanguard API endpoint URL
        token: Authentication token
        lookup_date: Date object for the In Stock Date to query
        added_since: Either empty string (all items), a date string "YYYY-MM-DD", 
                     or minutes as integer string like "30" for last 30 minutes
    """
    headers = {
        "Authorization": f"Token {token}",
        "Content-Type": "application/json",
    }
    
    payload = {
        "lookup_date": lookup_date.strftime("%Y-%m-%d"),
        "added_since": added_since,
    }
    
    try:
        response = requests.post(api_url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        if data.get("status") != "success":
            print(f"ERROR: API returned status '{data.get('status')}': {data.get('message', 'unknown error')}")
            sys.exit(1)
        
        return set(data.get("ipns", []))
    
    except requests.exceptions.RequestException as e:
        print(f"ERROR: Failed to query Vanguard API: {e}")
        sys.exit(1)


def write_markdown_report(report_path, order_date, dryrun_items, api_ipns,
                          missing_from_inventree, extra_in_inventree):
    """Write an insert-check summary as markdown next to the dry-run manifest."""
    added = sorted(api_ipns & {item["ipn"] for item in dryrun_items})
    not_added = [item for item in dryrun_items if item["ipn"] in missing_from_inventree]

    lines = [
        f"# Penguin Insert Check — {order_date.strftime('%Y-%m-%d')}",
        "",
        f"**Report:** `{report_path.name}`  ",
        f"**Checked:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}  ",
        f"**Dry-run IPNs:** {len(dryrun_items)} | **In InvenTree:** {len(added)}/{len(dryrun_items)}",
        "",
    ]

    # Added section
    lines.append(f"## ✅ Added ({len(added)})")
    lines.append("")
    if added:
        for ipn in added:
            item = next((i for i in dryrun_items if i["ipn"] == ipn), None)
            name = item["part_name"] if item else ""
            upc = item["upc"] if item else ""
            suffix = f" — {name}" if name else ""
            if upc:
                suffix += f" (ISBN: {upc})"
            lines.append(f"- `{ipn}`{suffix}")
    else:
        lines.append("_None_")
    lines.append("")

    # Not added section
    lines.append(f"## ❌ Not Added ({len(not_added)})")
    lines.append("")
    if not_added:
        for item in not_added:
            name = item["part_name"] or "—"
            upc_str = f" (ISBN: {item['upc']})" if item["upc"] else ""
            date_note = ""
            if item["store_date"] and item["store_date"] != order_date.strftime("%Y-%m-%d"):
                date_note = f" — store date was **{item['store_date']}** (expected {order_date.strftime('%Y-%m-%d')})"
            lines.append(f"- `{item['ipn']}` — {name}{upc_str}{date_note}")
    else:
        lines.append("_All items accounted for._")
    lines.append("")

    # Extra section (if any)
    if extra_in_inventree:
        lines.append(f"## ⚠️ Extra in InvenTree ({len(extra_in_inventree)})")
        lines.append("")
        for ipn in sorted(extra_in_inventree):
            lines.append(f"- `{ipn}`")
        lines.append("")

    md_path = report_path.with_name(report_path.stem + "_insert-check.md")
    with open(md_path, "w") as f:
        f.write("\n".join(lines))

    return md_path


def main():
    parser = argparse.ArgumentParser(description="Verify that all IPNs from a Penguin dry-run manifest were inserted into InvenTree.")
    parser.add_argument("date", nargs="?", help="Order date (YYYY-MM-DD or MMDD). Defaults to upcoming Wednesday.")
    parser.add_argument("--report", help="Explicit path to dry-run report xlsx. Overrides date-based lookup.")
    parser.add_argument("--api-url", default="https://inventree.justusbrothers.shop/plugin/cabal/vanguard/api/lookup-since/",
                        help="Vanguard API endpoint URL")
    parser.add_argument("--token", help="InvenTree API token. If not provided, loads from .env.")
    parser.add_argument("--added-since", default="", 
                        help="Filter by creation time: empty=all, 'YYYY-MM-DD'=date cutoff, or integer minutes (e.g. '30' for last 30 min)")
    
    args = parser.parse_args()
    
    # Parse date
    order_date = parse_date_arg(args.date)
    print(f"Penguin Insert Check — {order_date.strftime('%Y-%m-%d')}")
    print("=" * 60)
    
    # Find or use provided report
    if args.report:
        report_path = Path(args.report)
        if not report_path.exists():
            print(f"ERROR: Report file not found: {report_path}")
            sys.exit(1)
    else:
        report_path = Path(find_latest_penguin_dryrun_report(order_date))
    
    print(f"Dry-run report: {report_path.name}")
    print(f"API query date: {order_date.strftime('%Y-%m-%d')}")
    if args.added_since:
        print(f"Added since filter: {args.added_since}")
    print()
    
    # Load token
    token = args.token or load_env_token()
    if not token:
        print("ERROR: No API token provided. Use --token or set INVENTREE_API_TOKEN in .env")
        sys.exit(1)
    
    # Read dry-run report
    dryrun_items = read_dryrun_report(report_path)
    dryrun_ipns = {item["ipn"] for item in dryrun_items}
    
    print(f"Dry-run IPNs:        {len(dryrun_ipns)}")
    
    # Query API with added_since filter
    api_ipns = query_vanguard_api(args.api_url, token, order_date, args.added_since)
    print(f"API returned IPNs:   {len(api_ipns)}")
    print()
    
    # Compare
    missing_from_inventree = dryrun_ipns - api_ipns
    extra_in_inventree = api_ipns - dryrun_ipns
    
    print("Summary:")
    print(f"  Missing from InvenTree: {len(missing_from_inventree)}")
    print(f"  Extra in InvenTree:     {len(extra_in_inventree)}")
    print()
    
    # Report missing items with details
    if missing_from_inventree:
        print(f"Missing from InvenTree ({len(missing_from_inventree)}):")
        for item in dryrun_items:
            if item["ipn"] in missing_from_inventree:
                mismatch_note = ""
                if item["store_date"] and item["store_date"] != order_date.strftime("%Y-%m-%d"):
                    mismatch_note = f" ← MISMATCH (expected {order_date.strftime('%Y-%m-%d')})"
                
                print(f"  {item['ipn']} — {item['part_name']}" + (f" (ISBN: {item['upc']})" if item["upc"] else ""))
                if mismatch_note:
                    print(f"    Store Date in dry-run: {item['store_date']}{mismatch_note}")
        print()
    
    # Report extra items
    if extra_in_inventree:
        print(f"Extra in InvenTree ({len(extra_in_inventree)}):")
        for ipn in sorted(extra_in_inventree):
            print(f"  {ipn}")
        print()
    
    # Final status
    if not missing_from_inventree and not extra_in_inventree:
        print("✓ All items verified successfully. No discrepancies found.")
    elif not missing_from_inventree:
        print("⚠ All dry-run items are present in InvenTree, but there are extra items (possibly from previous runs or manual additions).")
    else:
        print(f"✗ {len(missing_from_inventree)} item(s) from the dry-run were not found in InvenTree with the expected date.")

    # Write markdown report next to the dry-run manifest
    md_path = write_markdown_report(
        report_path, order_date, dryrun_items, api_ipns,
        missing_from_inventree, extra_in_inventree,
    )
    print(f"\nMarkdown report written to: {md_path}")


if __name__ == "__main__":
    main()