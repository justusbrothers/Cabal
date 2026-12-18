# /plugins/Cabal/cabal/apps/convergence/pipeline.py
"""Convergence pipeline — runs the Sunday Show Prep stages in-process.

Stages (all reuse the verified tools/ scripts as the single source of truth):
  1. massage   — merge Lunar + Penguin shipment CSVs into category files
                 (tools/merged_massager.py)
  2. subpull   — parse the Comic Geeks sub-pulls CSV and build the filtered
                 orders workbook via Cerebro's generate_excel logic
                 (tools/sub_pull_helper.py + cabal.apps.cerebro.core)
  3. syncroth  — Vanguard date lookup + sub excel assigned IPNs combined into
                 one de-duped list (cabal.apps.vanguard + tools/syncroth_readier.py)
  4. whatnot   — run the combined IPN list through Syncroth's Whatnot parser
                 in-process and emit the upload CSV (cabal.apps.syncroth)
  5. vanguard  — split the syncroth lists back into regulars vs sub-pulls and
                 generate Vanguard's Game Day Strategy Report PDF
                 (cabal.apps.vanguard.pdf.generate_pdf_response)

The orchestrator extracts an uploaded zip, classifies files by name pattern,
runs the stages against a scratch Orders-style tree, and returns a results
zip plus a JSON-serialisable summary.
"""

import importlib.util
import io
import json
import os
import shutil
import tempfile
import zipfile
from datetime import date

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")


class PipelineError(Exception):
    """Raised when a pipeline stage cannot complete (user-facing message)."""


# ---------------------------------------------------------------- tool loading

def _load_tool(name):
    """Import a tools/ script by file path (lazy — page loads even if missing)."""
    path = os.path.join(TOOLS_DIR, f"{name}.py")
    if not os.path.isfile(path):
        raise PipelineError(f"pipeline tool missing on server: tools/{name}.py")
    spec = importlib.util.spec_from_file_location(f"convergence_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:  # pragma: no cover - dependency problems surface here
        raise PipelineError(f"failed to load tools/{name}.py: {exc}") from exc
    return mod


# ---------------------------------------------------------------- classification

def classify_files(src_dir):
    """Sort extracted CSVs into (lunar, penguin, subs) by filename pattern.

    Mirrors the naming conventions the CLI pipeline expects:
      Shipment_*.csv            -> Lunar shipment export
      delivery-detail-*.csv     -> Penguin Random House delivery detail
      *Pulls*ComicGeeks*.csv    -> Comic Geeks sub-pull list
    """
    lunar, penguin, subs = [], [], []
    for name in sorted(os.listdir(src_dir)):
        low = name.lower()
        if not low.endswith(".csv"):
            continue
        full = os.path.join(src_dir, name)
        if low.startswith("shipment_") and "-cleaned" not in low \
                and "-deduped" not in low and "previous-run" not in low:
            lunar.append(full)
        elif low.startswith("delivery-detail-"):
            penguin.append(full)
        elif "pulls" in low and "comicgeeks" in low.replace("-", "").replace("_", ""):
            subs.append(full)
    return lunar, penguin, subs


def _safe_extract(zip_bytes, dest):
    """Extract a zip, rejecting absolute paths and traversal outside dest."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for member in zf.namelist():
            if member.endswith("/"):
                continue
            base = os.path.basename(member)
            if not base or base.startswith("."):
                continue  # skip directories / hidden junk, keep it flat anyway
            target = os.path.join(dest, base)
            with zf.open(member) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


# ---------------------------------------------------------------- stage 1: massage

def stage_massage(work_dir, show_date):
    """Merge shipment CSVs into category xlsx/csv files. Returns summary dict."""
    mm = _load_tool("merged_massager")

    d = mm.normalize_date(show_date or None)
    ship_dir = os.path.join(work_dir, "Shipments")
    if not os.path.isdir(ship_dir):
        raise PipelineError("no Shipments dir in the uploaded zip")

    lunar_path, lunar_rows, lunar_dupes = mm.load_lunar_rows(ship_dir)
    penguin_rows, penguin_dupes = mm.load_penguin_rows(ship_dir)
    import glob as _glob
    penguin_files = sorted(_glob.glob(os.path.join(ship_dir, "delivery-detail-*.csv")))
    if lunar_path is None and not penguin_rows:
        raise PipelineError("no Lunar or Penguin shipment CSVs found in the zip")

    buckets = {name: [] for name in mm.CATEGORY_NAMES}
    for r in lunar_rows:
        buckets[mm.CATEGORY_BY_RANK[r.pop("_rank")]].append(r)
    for r in penguin_rows:
        buckets[r.pop("_category")].append(r)
    for rows in buckets.values():
        rows.sort(key=lambda r: ((r.get("Title") or "").upper(), r.get("_source") or ""))

    csv_dir = os.path.join(work_dir, "csv")
    os.makedirs(csv_dir, exist_ok=True)

    written_xlsx, written_csv, summary = {}, {}, {}
    for name in mm.CATEGORY_NAMES:  # hardcovers, trades, posters, bundles, issues
        rows = buckets[name]
        if not rows and name != "issues":
            continue
        xlsx_path = os.path.join(work_dir, f"{d}_{name}.xlsx")
        csv_path = os.path.join(csv_dir, f"{d}_{name}.csv")
        mm.write_xlsx(xlsx_path, rows)
        mm.write_csv(csv_path, rows)
        written_xlsx[name] = xlsx_path
        written_csv[name] = csv_path
        units = sum(int(r.get("Qty") or 0) for r in rows)
        n_lunar = sum(1 for r in rows if r["_source"] == "Lunar")
        summary[name] = {
            "titles": len(rows),
            "units": units,
            "lunar_titles": n_lunar,
            "penguin_titles": len(rows) - n_lunar,
        }

    report_path = os.path.join(work_dir, f"{d}_massage-report.md")
    mm.write_report_md(report_path, d, lunar_path, penguin_files,
                       lunar_dupes, penguin_dupes, buckets, written_xlsx, written_csv)
    return {"show_date": d, "categories": summary}


# ---------------------------------------------------------------- stage 2: sub pulls

class _FakePostRequest:
    """Minimal request shim so cerebro.generate_excel can run in-process."""

    method = "POST"

    def __init__(self, body_bytes):
        self.body = body_bytes


def stage_subpull(work_dir):
    """Parse the Comic Geeks sub-pulls CSV and build the filtered orders xlsx."""
    helper = _load_tool("sub_pull_helper")
    from cabal.apps.cerebro.core import generate_excel

    subs_dir = os.path.join(work_dir, "Subs")
    candidates = [f for f in sorted(os.listdir(subs_dir)) if f.lower().endswith(".csv")] \
        if os.path.isdir(subs_dir) else []
    if not candidates:
        raise PipelineError("no sub-pulls CSV found in the uploaded zip")
    csv_path = os.path.join(subs_dir, candidates[0])

    lunar_orders, penguin_orders, parsed_customers = helper.parse_and_group(csv_path)
    if not (lunar_orders or penguin_orders):
        raise PipelineError(f"sub-pulls CSV '{candidates[0]}' contained no order rows")

    payload = json.dumps({
        "lunarOrders": lunar_orders,
        "penguinOrders": penguin_orders,
        "parsedCustomers": parsed_customers,
    }).encode("utf-8")
    response = generate_excel(_FakePostRequest(payload))
    if not getattr(response, "content", b"").startswith(b"PK"):
        raise PipelineError("Cerebro workbook generation failed — see server logs")

    xlsx_path = os.path.join(subs_dir, "Filtered_Comic_Geeks_Orders.xlsx")
    with open(xlsx_path, "wb") as fh:
        fh.write(response.content)
    helper.write_report(work_dir, csv_path, lunar_orders, penguin_orders, parsed_customers)

    return {
        "source_csv": candidates[0],
        "lunar_titles": len(lunar_orders),
        "penguin_titles": len(penguin_orders),
        "customers": len(parsed_customers),
    }


# ---------------------------------------------------------------- stage 3: syncroth

def _guard_sys_exit(fn, *args):
    """Run a tools/ function that may sys.exit() on error; convert to PipelineError."""
    try:
        return fn(*args)
    except SystemExit as exc:
        raise PipelineError(str(exc) or "pipeline tool aborted") from exc


def stage_syncroth(work_dir, iso_date):
    """Vanguard date lookup + sub excel assigned IPNs -> combined de-duped list.

    Returns (summary_dict, regular_ipns, sub_lines) — the split lists feed
    downstream stages (vanguard PDF needs them separated again).
    """
    helper = _load_tool("syncroth_readier")
    from cabal.apps.vanguard.helpers import VanguardParser

    regular_ipns = VanguardParser.get_ipns_by_param_date(iso_date)
    if not regular_ipns:
        raise PipelineError(
            f"Vanguard returned 0 IPNs for {iso_date} — check the show date")

    sub_excel = os.path.join(work_dir, "Subs", "Filtered_Comic_Geeks_Orders.xlsx")
    if not os.path.isfile(sub_excel):
        raise PipelineError("sub excel missing — stage 2 did not produce it")
    sub_lines = _guard_sys_exit(helper.read_assigned_ipns, sub_excel)
    if not sub_lines:
        raise PipelineError("no prefixed IPNs found on the All Assigned IPNs tab")

    combined = list(dict.fromkeys(regular_ipns + sub_lines))  # regulars first, de-duped

    txt_path = os.path.join(work_dir, f"{iso_date}_syncroth_ipns.txt")
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(combined) + "\n")

    subs_by_customer = {}
    for line in sub_lines:
        cust = line.split(":", 1)[0] if ":" in line else "(no prefix)"
        subs_by_customer[cust] = subs_by_customer.get(cust, 0) + 1

    report_path = os.path.join(work_dir, f"{iso_date}_syncroth-readier-report.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(f"# Syncroth Readier Report — {iso_date}\n\n")
        fh.write("Generated by Convergence (Cabal web app).\n\n")
        fh.write("## Sources\n\n")
        fh.write("| Source | Count |\n|--------|-------|\n")
        fh.write(f"| Vanguard date lookup (`lookup-since`, {iso_date}) | {len(regular_ipns)} |\n")
        fh.write("| Sub excel `Filtered_Comic_Geeks_Orders.xlsx` → All Assigned IPNs "
                 f"| {len(sub_lines)} |\n")
        fh.write(f"| **Combined (de-duped)** | **{len(combined)}** |\n\n")
        fh.write("## Sub lines by customer\n\n")
        for cust in sorted(subs_by_customer):
            fh.write(f"- {cust}: {subs_by_customer[cust]}\n")
        fh.write("\n## Output\n\n")
        fh.write(f"- `{txt_path}` — paste into the Syncroth scan form `ipn_list` textarea.\n")

    summary = {
        "regulars": len(regular_ipns),
        "subs": len(sub_lines),
        "combined": len(combined),
    }
    return summary, regular_ipns, sub_lines


# ------------------------------------------------------- stage 4: whatnot export

class _FakeSyncrothRequest:
    """Minimal request shim so Syncroth's Whatnot parser can run in-process."""

    method = "POST"

    def __init__(self, post):
        self.POST = post
        self.GET = {}
        self.session = {}
        self.headers = {}


def stage_whatnot_export(work_dir, iso_date):
    """Combined IPN list -> Syncroth Whatnot parser -> upload CSV.

    Mirrors the Syncroth scan form's CSV export path (parser=whatnot,
    Auction listing) with the show-date 'In Stock' suffix baked in.
    """
    import csv as _csv

    from cabal.apps.syncroth.core import Syncroth
    from cabal.apps.syncroth.helpers import format_date_str
    from cabal.apps.syncroth.parsers import build_whatnot_data_file

    txt_path = os.path.join(work_dir, f"{iso_date}_syncroth_ipns.txt")
    if not os.path.isfile(txt_path):
        raise PipelineError("combined IPN list missing — stage 3 did not produce it")
    with open(txt_path, encoding="utf-8") as fh:
        ipn_text = fh.read().strip()
    if not ipn_text:
        raise PipelineError("combined IPN list is empty")

    suffix = f"[In Stock: {format_date_str(iso_date)}]"
    fake_request = _FakeSyncrothRequest({
        "parser": "whatnot",
        "ebay_listing_type": "FixedPriceItem",
        "whatnot_listing_type": "Auction",
        "whatnot_custom_suffix": suffix,
        "ipn_list": ipn_text,
    })

    view = Syncroth()
    export_items = view.process_ipn_list(ipn_text)
    skipped = list(getattr(view, "skipped", []))
    if not export_items:
        raise PipelineError("Syncroth matched 0 IPNs — nothing to export")

    csv_text = build_whatnot_data_file(
        export_items,
        request=fake_request,
        whatnot_listing_type="Auction",
    )

    rows = list(_csv.reader(io.StringIO(csv_text)))
    body_rows = rows[1:] if rows else []
    units = 0
    for row in body_rows:
        try:
            units += int(row[4])
        except (IndexError, ValueError):
            pass

    csv_path = os.path.join(work_dir, f"{iso_date}_whatnot_upload.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(csv_text)

    # Companion report: every IPN Syncroth dropped (not found / zero stock),
    # so nothing vanishes silently between stages.
    skipped_path = os.path.join(work_dir, f"{iso_date}_whatnot_skipped.csv")
    with open(skipped_path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = _csv.writer(fh)
        writer.writerow(["IPN", "Reason", "Detail"])
        for entry in skipped:
            writer.writerow([entry["ipn"], entry["reason"], entry["detail"]])

    return {
        "items": len(body_rows),
        "units": units,
        "suffix": suffix,
        "skipped_count": len(skipped),
        # Cap the list so the summary response header stays small; the full
        # list always lives in {date}_whatnot_skipped.csv inside the zip.
        "skipped": skipped[:200],
    }


# ------------------------------------------------------- stage 5: vanguard PDF

def stage_vanguard_pdf(work_dir, iso_date, regular_ipns, sub_lines):
    """Split syncroth lists -> Vanguard Game Day Strategy Report PDF.

    Mirrors the Vanguard form's post handler: plain IPNs become title items,
    PACK-looking IPNs go through parse_pack_entry so section 2 of the PDF can
    list their components. Sub lines are already in "Customer:IPN" form, which
    is exactly what calculate_sub_totals expects.
    """
    from cabal.apps.vanguard.helpers import VanguardParser
    from cabal.apps.vanguard.pdf import generate_pdf_response
    from cabal.utils import clean_text

    items = []
    for ipn in regular_ipns:
        if "PACK" in ipn.upper():
            pack_item = VanguardParser.parse_pack_entry(ipn)
            if pack_item:
                pack_item["Title"] = clean_text(pack_item.get("Title", ""))
                items.append(pack_item)
                continue
        raw_title = VanguardParser.get_inventree_part_name(ipn)
        items.append({"IPN": ipn, "Title": clean_text(raw_title), "Description": ""})

    sub_pulls_raw = "\n".join(sub_lines)
    response = generate_pdf_response(items, sub_pulls_raw)
    pdf_bytes = getattr(response, "content", b"") or b""
    if not pdf_bytes.startswith(b"%PDF"):
        raise PipelineError("Vanguard PDF generation failed — see server logs")

    pdf_name = f"{iso_date}_vanguard_game_day_strategy_report.pdf"
    with open(os.path.join(work_dir, pdf_name), "wb") as fh:
        fh.write(pdf_bytes)

    return {
        "items": len(items),
        "sub_pulls": len(sub_lines),
        "pdf": pdf_name,
    }


# ---------------------------------------------------------------- orchestrator

def run_pipeline(zip_bytes, show_date=None, run_massager=True, run_subpulls=False, run_syncroth=False):
    """Full pipeline: extract zip -> massage -> subpull -> syncroth -> whatnot -> vanguard.

    Returns (results_zip_bytes, summary_dict). Raises PipelineError on failure.
    """
    if not zip_bytes:
        raise PipelineError("uploaded zip is empty")

    with tempfile.TemporaryDirectory(prefix="convergence_") as tmp:
        extract_dir = os.path.join(tmp, "upload")
        work_dir = os.path.join(tmp, "orders")
        os.makedirs(extract_dir)
        os.makedirs(work_dir)

        try:
            _safe_extract(zip_bytes, extract_dir)
        except zipfile.BadZipFile as exc:
            raise PipelineError("uploaded file is not a valid zip archive") from exc

        lunar, penguin, subs = classify_files(extract_dir)
        if not (lunar or penguin):
            raise PipelineError(
                "no shipment CSVs found — expected Shipment_*.csv and/or delivery-detail-*.csv")
        if not subs:
            raise PipelineError(
                "no sub-pulls CSV found — expected a *Pulls*ComicGeeks*.csv file")

        ship_dir = os.path.join(work_dir, "Shipments")
        subs_dir = os.path.join(work_dir, "Subs")
        os.makedirs(ship_dir)
        os.makedirs(subs_dir)
        for path in lunar + penguin:
            shutil.copy2(path, os.path.join(ship_dir, os.path.basename(path)))
        for path in subs:
            shutil.copy2(path, os.path.join(subs_dir, os.path.basename(path)))

        # Run stages based on selection
        massage_summary = None
        subpull_summary = None
        syncroth_summary = None
        regular_ipns = []
        sub_lines = []
        iso_date = show_date
        
        if run_massager:
            massage_summary = stage_massage(work_dir, show_date)
            iso_date = massage_summary["show_date"]
        
        if run_subpulls and massage_summary:  # Only run subpulls if massager was run
            subpull_summary = stage_subpull(work_dir)
        elif not run_subpulls and run_massager:
            # If massager ran but subpulls skipped, set up empty summary
            subpull_summary = {}
        elif run_subpulls and not run_massager:  
            # Sub pulls without massager is problematic - skip if no data available
            pass
        
        if run_syncroth:
            # If we have the date, we can proceed with syncroth
            if iso_date is None:
                if massage_summary:
                    iso_date = massage_summary["show_date"]
                else:
                    try:
                        # Use the global date import to avoid scoping issues
                        iso_date = (show_date or date.today().isoformat())
                    except Exception:
                        iso_date = date.today().isoformat()
            if iso_date:
                syncroth_summary, regular_ipns, sub_lines = stage_syncroth(work_dir, iso_date)
            else:
                raise PipelineError("Cannot run Syncroth without a valid show date")
        
        # If we have the required data to proceed with whatnot and vanguard
        if syncroth_summary or (run_massager and run_subpulls):
            whatnot_summary = stage_whatnot_export(work_dir, iso_date)
            vanguard_summary = stage_vanguard_pdf(work_dir, iso_date, regular_ipns, sub_lines)
        else:
            # Set defaults for the summary if stages were skipped
            whatnot_summary = {"items": 0, "units": 0, "suffix": "", "skipped_count": 0, "skipped": []}
            vanguard_summary = {"items": 0, "sub_pulls": 0, "pdf": None}

        summary = {
            "show_date": iso_date,
            "generated": date.today().isoformat(),
            "massage": massage_summary["categories"] if massage_summary else {},
            "subpull": subpull_summary if subpull_summary else {},
            "syncroth": syncroth_summary if syncroth_summary else {},
            "whatnot": whatnot_summary,
            "vanguard": vanguard_summary,
        }

        # Bundle everything including the raw uploads into a results zip.
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _dirs, files in os.walk(work_dir):
                for name in sorted(files):
                    full = os.path.join(root, name)
                    arc = os.path.relpath(full, work_dir)
                    zf.write(full, arc)
        return buf.getvalue(), summary