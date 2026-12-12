# Merged Massager - Sunday Show Prep Update

## What Changed

The massager now merges Lunar and Penguin data into unified category files instead of keeping them separate.

### Output Files (2026-12-16)

All files are in `/home/b/JustUsBrothers/Orders/2026-12-16/` (parent directory, NOT in Shipments):

| File | Titles | Units | Lunar | Penguin |
|------|--------|-------|-------|---------|
| `2026-12-16_hardcovers.xlsx` | 3 | 4 | 3 | 0 |
| `2026-12-16_trades.xlsx` | 24 | 41 | 24 | 0 |
| `2026-12-16_posters.xlsx` | 4 | 4 | 4 | 0 |
| `2026-12-16_bundles.xlsx` | 1 | 1 | 1 | 0 |
| `2026-12-16_issues.xlsx` | 119 | 247 | 69 | 50 |

Each xlsx also gets a CSV twin in `<order dir>/csv/`, plus a run report:

| Extra output | Contents |
|------|----------|
| `csv/<date>_<category>.csv` | Same data as each xlsx, plain CSV |
| `<date>_massage-report.md` | Inputs used, every de-dupe (Lunar codes + Penguin ISBNs), category summary table, and full item listings for hardcovers/trades/posters/bundles (issues get a count summary) |

### Unified Schema

Each file contains both distributors' data with this structure (Vanguard-parseable —
identical to Lunar's raw export columns):

```
Code | Title | Qty | Retail | Discount | Discounted Price | Total | UPC |
PO Number | In-Store Date | Item Category | Country of Origin
```

- **Lunar rows**: All fields populated straight from the raw export (UPC, pricing,
  PO Number, Item Category, Country of Origin)
- **Penguin rows**: ISBN goes into both `Code` and `UPC` (treated the same downstream);
  `In-Store Date` = on-sale date; `Item Category` = category name; pricing/PO/Country
  left blank (not provided by Penguin)
- Distributor identity is tracked internally (`_source`) for the massage report only —
  it is not a column in the data files

### Cleaning Logic (Unchanged)

The massager uses the exact same cleaning logic as before:

**Lunar:**
- Strip preamble lines above header
- Deduplicate by Code (sum Qty, recalculate Total)
- Classify via `group_rank()`: bundles → posters → trades → hardcovers → issues

**Penguin:**
- Merge all `delivery-detail-*.csv` files
- Strip preamble above "Carton #" header
- Deduplicate by ISBN (sum quantities)
- Classify via `classify()`: posters → trades → hardcovers → bundles → issues

### Usage

```bash
python3 /home/b/Sites/justusbrothers.shop/Cabal/tools/merged_massager.py [DATE]
```

Where DATE is YYYY-MM-DD or MMDD (defaults to upcoming Wednesday).

## Next Steps

See `PLAN.md` for the full pipeline state. The merged files are shaped to feed a future
dry-run step (currently skipped): UPC and ISBN share one column, so routing is automatic —
UPC → Metron API via Spectacle; ISBN with 978/979 prefix → Google Books via Spectacle.