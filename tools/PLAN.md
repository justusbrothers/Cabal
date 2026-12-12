# Sunday Show Prep — Pipeline Plan & Agent Handoff

Last updated: 2026-12-12 (added Syncroth Readier helper — see below)

This file is the single source of truth for where the pipeline stands. It is written
so a fresh agent can read it and pick up exactly where we left off. Read this first,
then `MERGED_MASSAGER_SUMMARY.md` for massager specifics.

---

## Pipeline Overview

```
Raw shipment CSVs (Lunar + Penguin)
        │
        ▼
[1] MERGED MASSAGER  ✅ BUILT — tools/merged_massager.py
        │   cleans, de-dupes, merges both distributors into unified category files
        ▼
[2] NEXUS UPLOAD / PART CREATION  ⏭️ SKIPPED (manual in prod for now)
        │   upload CSV to Nexus web front end; create parts in production
        ▼
[3] DRY RUN  ⏭️ SKIPPED FOR NOW (planned future helper)
        │   simulate inserts: UPC → Metron/Spectacle, ISBN 978/979 → Google Books
        ▼
[4] INSERT CHECK / REPORTING  🔮 FUTURE — not yet discussed in detail
```

**Steps [2] and [3] are deliberately skipped for the current flow.** For the
2026-12-16 order, the user uploaded the issues CSV to Nexus manually and created all
parts in prod by hand. These two steps will be automated later — do NOT run them
without explicit user approval.

---

## What Exists Today

### `tools/` directory (this dir) — home for ALL pipeline helpers

| File | Purpose |
|------|---------|
| `merged_massager.py` | The main helper. Merges Lunar + Penguin raw exports into unified category files, with CSV twins and a run report. |
| `MERGED_MASSAGER_SUMMARY.md` | Detailed massager docs: schema, cleaning logic, usage. |
| `sub_pull_helper.py` | ✅ BUILT & VERIFIED (2026-12-12) — raw ComicGeeks sub pull-list CSV → POST to Cerebro generate-excel API → xlsx + report. Details in "Sub Pull Helper" section below. |
| `syncroth_readier.py` | ✅ BUILT & VERIFIED (2026-12-12) — vanguard date lookup + sub excel assigned IPNs → paste-ready Syncroth scan-form list + report. Details in "Syncroth Readier" section below. |
| `PLAN.md` | This file — pipeline state and handoff notes. |

Convention going forward: every new helper lives in `tools/`, ships with its own
markdown report output next to the data files, and gets documented here.

### Step [1] — Merged Massager (DONE)

- **Run:** `python3 tools/merged_massager.py [DATE]` (DATE = YYYY-MM-DD or MMDD;
  defaults to upcoming Wednesday)
- **Inputs:** `<order dir>/Shipments/Shipment_*.csv` (Lunar) and
  `delivery-detail-*.csv` (Penguin, multiple files merged)
- **Outputs** in the order parent dir `/home/b/JustUsBrothers/Orders/<date>/`
  (NOT inside Shipments):
  - `<date>_hardcovers.xlsx`, `_trades.xlsx`, `_posters.xlsx`, `_bundles.xlsx`,
    `_issues.xlsx` — only categories that exist are written; issues always written
  - `csv/<date>_<category>.csv` — CSV twin of every xlsx (this is what gets uploaded
    to Nexus)
  - `<date>_massage-report.md` — inputs, all de-dupes, category summary, item listings

- **Unified schema** (Vanguard-parseable; identical to Lunar's raw export columns):

  ```
  Code | Title | Qty | Retail | Discount | Discounted Price | Total | UPC |
  PO Number | In-Store Date | Item Category | Country of Origin
  ```

  - Lunar rows: all fields from the raw export.
  - Penguin rows: ISBN/UPC in both `Code` and `UPC` (treated identically downstream);
    `In-Store Date` = on-sale date; `Item Category` = category name; pricing, PO Number,
    Country of Origin blank (Penguin doesn't provide them).
  - No Author column. Distributor identity is internal only (`_source`), shown in the
    massage report but not in data files.

- **Cleaning logic** is unchanged from the original skills and imports them read-only:
  - Lunar: strip preamble, dedupe by Code (sum Qty, recalc Total), classify via
    `group_rank()` → bundles/posters/trades/hardcovers/issues
  - Penguin: merge delivery files, strip preamble above "Carton #" header, dedupe by
    ISBN (sum qty), classify via `classify()`

- **2026-12-16 run totals:** hardcovers 3/4 units, trades 24/41, posters 4/4,
  bundles 1/1, issues 119 titles / 247 units (69 Lunar + 50 Penguin).

---

## Sub Pull Helper — FULL BUILD SPEC (in progress)

> This section is the complete handoff for building `tools/sub_pull_helper.py`.
> It was written so a fresh agent can implement it WITHOUT re-deriving anything:
> every discovery below was verified against live sources. Source files to port
> from are listed; they read cleanly and need no Django at runtime except where noted.

### Goal & status

Automate what is currently done manually via the Cerebro web UI: take a raw
ComicGeeks subscription pull-list CSV and produce an Excel workbook that looks
exactly like `/home/b/JustUsBrothers/Orders/2026-12-16/Subs/Filtered_Comic_Geeks_Orders.xlsx`
(the reference output), plus a markdown report next to it.

**Status: ✅ BUILT AND VERIFIED 2026-12-12.** Output matches the reference workbook
with **zero cell diffs** across all 10 sheets (incl. per-customer loaded/TBD tab names).

### As built — Cerebro API approach (supersedes Steps 2–3 below)

The original spec planned to port IPN resolution + Excel generation locally.
The shipped helper instead **reuses the server**: it only ports Step 1 (CSV parse &
grouping from `parsers.js`), builds the three JSON structures (`lunarOrders`,
`penguinOrders`, `parsedCustomers` — exact field names per parsers.js lines 266–301),
and POSTs them to:

```
POST {base_url}/plugin/cabal/cerebro/generate-excel/
Headers: Authorization: Token <api_token>, Content-Type: application/json
→ returns the Filtered_Comic_Geeks_Orders.xlsx binary
```

Verified live facts:
- The plugin view requires auth (401 without it) but **accepts the InvenTree API token**
  via `Authorization: Token` — no session/CSRF needed (`@csrf_exempt`).
- Token resolution in the helper: `--token` flag → `SUB_PULL_TOKEN` env var →
  `~/.config/weekly-show-banner/config.json` (`api_token` key).
- IPN resolution, shorthand mapping, tables/formulas/formatting all happen server-side —
  Steps 2–3 of the old spec are NOT implemented locally and don't need to be.

Usage: `python3 tools/sub_pull_helper.py <pulls.csv> [-o OUTDIR]`
Outputs next to input (or OUTDIR): `Filtered_Comic_Geeks_Orders.xlsx` +
`<date>_subpull-report.md` (customer table, Lunar/Penguin order listings).

Verification run: 2026-12-16 CSV → 24 lunar / 15 penguin / 7 customers; all sheets and
cells identical to the reference xlsx.

The remainder of this section is kept as reference for the server-side behavior.

### CLI design

```
python3 tools/sub_pull_helper.py <input.csv> [-o OUTDIR]
```

- `-o/--outdir` defaults to the input CSV's directory (reference xlsx lives next to raw CSV).
- Output workbook name: `Filtered_Comic_Geeks_Orders.xlsx` (matches Cerebro download name & reference).
- Report: `<date>_subpull-report.md` in outdir (date parsed from filename or FOC Date column).
- Dependencies available on host: pandas 3.1.2, openpyxl 3.1.5 (verified). Use stdlib urllib for API.

### Input CSV schema (verified, 54 lines incl. header)

Test case: `/home/b/JustUsBrothers/Orders/2026-12-16/Subs/Pulls-2026-12-16-weeklycustomers-2-ComicGeeks.csv`
Columns: `Comic, Publisher, Lunar, Diamond, LOCG, UPC/ISBN10, ISBN13, Release Date,
FOC Date, Customer, Customer Username, Customer Code, Customer Email, Customer Phone,
Date Pulled, Cover Price, Our Price, Quantity, Status`

### Step 1 — Parse & group (port `cabal/static/cabal/js/cerebro/parsers.js`)

CSV parse: standard quoted-field handling; trim headers; **skip rows with fewer fields
than the header count**. Per row:

- `lunar = (row["Lunar"] or "").strip()`
- `upc  = (row["UPC/ISBN10"] or "").strip()`
- `qty  = parseInt(row["Quantity"]) || 1` → JS semantics: leading-int parse, NaN **or 0** → 1
- `price = row["Our Price"] or "0.00"` — **kept as a STRING** (matters for master sheets)
- `customer = row["Customer"] or "Unknown"`; `code = row["Customer Code"] or "N/A"`
- `email/phone` default `"N/A"`; `focDate = row["FOC Date"] or "N/A"`; `publisher = row["Publisher"] or ""`

Grouping (`processAndGroupOrders`) — Python dicts preserve insertion order, matching JS:

- If `lunar`: aggregate into `lunar_orders[lunar]` = `{comic, publisher, lunar, qty(sum), price(first), focDate, customers{name: qty}}`
- Else: key = `upc or comic`, same shape into `penguin_orders[key]` (with `upc` field)
- **Every row** also pushed to `parsed_customers[customer]` = `{info:{email,phone,code} (from first row), items:[...all rows in CSV order...]}` regardless of lunar/penguin
- Master sheets and customer tabs iterate these dicts in insertion order.

### Step 2 — IPN resolution (port `cabal/utils/comics.py`, via local matching)

**InvenTree API facts (verified live):**
- Config: `/home/b/.config/weekly-show-banner/config.json` → `{"base_url": "https://inventree.justusbrothers.shop", "api_token": "inv-fe..."}`; auth header `Authorization: Token <token>`.
- **NOT reachable from the run_python sandbox** — helper must run on host (shell_command).
- ⚠️ The Part API **ignores `name`, `name__icontains`, `name__iexact`, `part_category__name` filters** (all return full count 6857). Only `IPN=` works; `search=` is fuzzy/unreliable.
- **Therefore:** download ALL parts once via pagination `/api/part/?limit=1000&offset=N` (~2.7s/page, ~7 pages ≈ 20s), keep `pk`, `name`, `IPN`; sort by pk ascending (mimics Django default ordering); then replicate filter semantics locally in Python:
  - icontains = case-insensitive substring (`lower() in lower()`)
  - iexact = case-insensitive equality
- Part IPN field is uppercase `IPN` in the REST dump. Skip the Parameter-table fallback; missing/empty IPN → `NO_IPN_ASSIGNED` (note in report).

**Resolution cascade (verbatim from comics.py):**
1. `extract_title_and_cover`: regex `^(.*?)(?:[\s\-:]+)(Cover\s+[A-Za-z0-9]+)` IGNORECASE on stripped title → `(base, cover_designation)`, else `(clean, None)`.
2. With cover designation: parts where name icontains base AND icontains cover designation.
3. Without: iexact base; if none → (iexact `"{base} Cover A"` OR iexact `"{base} - Cover A"` OR icontains base) EXCLUDING names containing "Cover B"/"Cover C"/"Cover D"/"Cover E"/"Variant"; if still none → plain icontains base.
4. Take FIRST match (pk order); its IPN, else `NO_IPN_ASSIGNED`. No matches at all → `NO_IPN_ASSIGNED`.
5. Cache per title in a dict (`get_ipn_for_comic_title(title, cache)` semantics). Empty title → `NO_IPN_ASSIGNED` immediately.

### Step 3 — Excel generation (port `cabal/apps/cerebro/core.py` verbatim)

core.py is 484 lines; port these functions as-is minus Django imports:
`create_excel_table`, `generate_customer_shorthand`, `apply_fluffy_row_formatting`,
`_build_lunar_master_sheet`, `_build_penguin_master_sheet`, `_build_customer_sheet`,
`_build_ipn_summary_sheet`, `_autofit_columns`. Only needs pandas + openpyxl.

Key structural facts (all verified against reference workbook):
- **Sheet order:** `🌕 Lunar Orders`, `🐧 Penguin Orders`, one tab per customer (parsed_customers insertion order), `📋 All Assigned IPNs`.
- **Lunar master** (`Master_Lunar_Orders` table, TableStyleMedium9): Qty, Comic Title, IPN (**unprefixed**), Publisher, Lunar Code, FOC Date, Customer Name(s) (names joined `", "`), Price. Col H number format `"$"#,##0.00`. **Price stays the raw string** from parsing.
- **Penguin master** (`Master_Penguin_Orders`): same but col E is "UPC / ISBN".
- **Customer tabs:** named `{shorthand} ({loaded},{tbd})` when tbd>0 else `{shorthand} ({loaded})`; e.g. `Palacito (16,5)`, `Na (0,2)` (code "N/A" → shorthand "Na"). Cols: Qty, Comic Title, IPN (`{shorthand}:{IPN}` for loaded; literal `NO_IPN_ASSIGNED` for TBD), Publisher, Lunar Code, FOC Date, Price (**float** here — `float(price or 0)`; qty also float).
- Two Excel tables per tab: `{Identifier}_Loaded` (TableStyleMedium2) and `{Identifier}_TBD` (TableStyleMedium5). Identifier = `re.sub(r"\W+", "_", clean_name).strip("_")`.
- **TBD table header row = `len(cust_loaded_rows) + 4`** (loaded df incl. its total row is written at startrow=0; TBD written via second `to_excel(startrow=t2_header_row - 1)` on same sheet).
- Total rows are appended to the dfs so they ARE written, but sit **outside** the table ranges (table max_row excludes them). Loaded totals: formulas `=SUM({tbl}[Qty])` and `=ROUND(SUM({tbl}[Price]) * {1 - DISCOUNT_RATE}, 2)` → renders `* 0.9`; labels "Total (10% Discount Applied)" / "Total Unassigned (10% Discount Applied)". When loaded count is 0, totals are literal `0` / `0.0` instead of formulas.
- Customer tabs hide columns E and F. All Assigned IPNs sheet (`Master_All_Assigned_IPNs`, TableStyleMedium9): Qty, Comic Title, Prefixed IPN, Publisher, Lunar Code, FOC Date, Price, Customer Name; hides cols E, F, H; price col is 7 (right-aligned).
- Row formatting: header row height 26, data rows 21; alignment center for cols 1/3/5/6 on header (others left); data: col 1 centered, price col right, rest left.
- Autofit: width = `max(max_len + 5, 12)`; formula cells (`str.startswith("=")`) count as length 12.
- Sheet-title sanitization: replace `[\\*?:/\[\]]` with `-`, strip `"' -"`, truncate base to fit 31 chars incl. count suffix.

### Constants (verified importable / values)

- `cabal/constants.py` imports cleanly WITHOUT Django → helper may do `sys.path.insert(0, repo_root); from cabal.constants import CUSTOMER_CODE_MAP`. Map: `{"OG01": "Arik", "OG03": "J3rm", "OG06": "JNor", "OG07": "Palacito", "OG08": "Leeroy", "SUB01": "MetalWiz", "SUB02": "sunbeamless"}`.
- `generate_customer_shorthand(code)`: map lookup first; else strip non-word chars, split — ≥2 parts → `{FirstInitial}{LastCap}`, 1 part → capitalize, empty → "Cust". ("N/A" → "Na".)
- `DISCOUNT_RATE = 0.10` (`cabal/utils/constants.py`; try import with fallback to literal 0.10 if that module pulls Django).

### Step 4 — Markdown report

Write `<date>_subpull-report.md` next to the xlsx: input file, timestamp, InvenTree base URL + total part count fetched, per-customer summary (code → shorthand, loaded/TBD counts), Lunar/Penguin row counts, All-Assigned-IPNs row count, and a list of every NO_IPN_ASSIGNED item (title + customer).

### Test plan

1. Run against the 2026-12-16 raw CSV via `shell_command` on host.
2. Compare to reference xlsx: sheet names/order, table refs & styles, formulas, hidden cols. Expected reference counts: Lunar 24 rows, Penguin 15, All Assigned IPNs 37. **Live IPN resolution may differ from the reference snapshot — that's expected**, not a bug.
3. Document in this file + add `SUB_PULL_HELPER_SUMMARY.md` per tools/ convention; then show user result + report.

---

## Syncroth Readier — BUILT & VERIFIED 2026-12-12

### Goal

Build the paste-ready IPN list for the Syncroth scan form (`ipn_list` textarea,
syntax per `cabal/apps/syncroth/core.py` `process_ipn_list`: plain IPNs = regular
pulls, `Customer:IPN` lines = sub pulls). Combines two sources:

1. **Vanguard date lookup** (regular pulls): `POST {base_url}/plugin/cabal/vanguard/api/lookup-since/`
   with `{"lookup_date": "<YYYY-MM-DD>"}` + `Authorization: Token <token>` →
   `{"status":"success","ipns":[...]}`. Server does an icontains match on a Parameter's
   data field (`cabal/apps/vanguard/listings.py` `get_ipns_by_param_date`).
2. **Sub excel** `<order dir>/Subs/Filtered_Comic_Geeks_Orders.xlsx`, sheet
   `📋 All Assigned IPNs` (emoji prefix required), `Prefixed IPN` column — already in
   `Customer:CB_IPN` sub syntax.

### Usage & outputs

```
python3 tools/syncroth_readier.py [DATE] [-o OUTDIR] [--sub-excel PATH] [--token TOKEN]
```

- DATE = ISO `YYYY-MM-DD`, defaults to upcoming Wednesday. **Must be ISO** —
  `12/16/2026` returns 0 results; `2026-12-16` works.
- Token resolution: `--token` → `SYNCROTH_TOKEN` env var →
  `~/.config/weekly-show-banner/config.json` (`api_token`). Base URL from config,
  fallback `https://inventree.justusbrothers.shop`.
- Outputs in the order dir `/home/b/JustUsBrothers/Orders/<date>/`:
  - `<date>_syncroth_ipns.txt` — regulars first, then sub lines, de-duped
    (order-preserving). Paste straight into Syncroth.
  - `<date>_syncroth-readier-report.md` — source counts + sub lines per customer.
- Sub excel discovery: default `Subs/Filtered_Comic_Geeks_Orders.xlsx`, else newest
  `*Comic*Geeks*.xlsx` in Subs (ignores `~$` lock files).

### Verified facts / gotchas

- Endpoint path is `/plugin/cabal/vanguard/api/lookup-since/` — the shorter
  `/vanguard/api/lookup-since/` returns a misleading CSRF error.
- Token auth via curl works fine, no CSRF issues on this endpoint.
- **2026-12-16 run:** 104 regular + 44 sub = 148 combined lines. User compared both
  lists against their manual process: "1:1. bingo."
- Known naming drift (NOT reconciled, by user decision): sub excel IPNs can differ
  from vanguard's current names for the same comic, e.g. `CB_DC_ABSOLUTEBATMAN-001`
  vs `CB_DC_ABSOLUTEBATMAN_BAM-001`. No fuzzy matching — don't invent any.

---

## Skipped Steps — Future Work

### Step [2] — Nexus Upload & Part Creation (currently manual)

- Today the user uploads `<date>_issues.csv` to the Nexus web front end and creates
  parts in production manually.
- Future helper should automate: read the merged CSVs, push rows through Nexus part
  creation, handle existing-part collisions gracefully.
- Open questions when we build it: which categories get uploaded (issues only so far?),
  how Penguin rows without pricing are handled at insert time, error reporting format.

### Step [3] — Dry Run (planned, not started)

- The `nexus-lunar-dryrun` skill exists at
  `/home/b/.lmstudio/skills/nexus-lunar-dryrun/` and can route:
  - UPC → Metron API via Spectacle (Lunar comics; also covers Penguin comic rows whose
    "ISBN" field is actually a UPC, e.g. Marvel `7596062...`)
  - ISBN with 978/979 prefix → Google Books via Spectacle (Penguin books)
- Output format: Batch Ingestion Dry-Run Report xlsx with Simulated Inserted / Errored
  sheets, matching the Nexus web front end.
- The merged issues CSV is already in the right shape to feed this — single UPC column
  holds both UPCs and ISBNs.

### Step [4] — Insert Check / Reporting (vague future)

- Not yet specified by the user. Likely: verify prod parts match the order after
  insertion, produce a show-prep summary. Ask the user before assuming.

---

## Key Paths & Constraints

| What | Path | Notes |
|------|------|-------|
| Workspace / tools home | `/home/b/Sites/justusbrothers.shop/Cabal/tools/` | All helpers live here |
| Orders root | `/home/b/JustUsBrothers/Orders/<date>/` | Outputs go in the date dir, not Shipments |
| Raw inputs | `<order dir>/Shipments/` | Lunar `Shipment_*.csv`, Penguin `delivery-detail-*.csv` |
| Sunday show prep skill (READ-ONLY) | `/home/b/.lmstudio/skills/sunday-show-prep/` | `massager.py`, `penguin_massager.py` imported by merged_massager; dir is protected, do not modify |
| Dry-run skill (reference only) | `/home/b/.lmstudio/skills/nexus-lunar-dryrun/` | Not to be run without user approval |

## Working Agreements

- **Hold and await instructions** between pipeline steps — never auto-advance.
- Every helper writes a markdown report next to its data outputs (de-dupes, listings,
  summary counts).
- CSV twins accompany xlsx outputs so there's always an upload-ready CSV.
- Don't modify the skill dirs; import them read-only or reimplement in `tools/`.

## Known Quirks / Watch List

- **BARBARIAN BEHIND BARS TP (2026-12-16 trades) has Qty 0** — two raw Lunar lines
  summed to zero (one was a cancellation line). Matches original massager behavior;
  flagged in the massage report. User may want to drop or restore such rows.
- 12 Lunar dupes in 2026-12-16 had differing PO Numbers ('sub- 11/16' vs 'reg 11/16');
  first value is kept (existing skill logic).
- Penguin provides no pricing — merged rows have blank Retail/Discounted Price/Total.
- Penguin comic "ISBNs" are really UPCs; only true book ISBNs start with 978/979.