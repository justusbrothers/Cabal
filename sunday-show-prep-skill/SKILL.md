---
name: sunday-show-prep
display-name: Sunday Show Prep
description: Complete end-to-end automation for Lunar and Penguin comic order processing — massage, dry-run, insert-check, and reporting. Handles both distributors in one workflow starting from raw shipment files.
---

# Sunday Show Prep

This skill automates the entire pipeline for preparing comics for your Whatnot show:
1. **Massage** — Clean up raw CSV exports from Lunar Distribution and Penguin Random House
2. **Dry-Run** — Run Spectacle lookups to generate proper CB_* IPNs before insertion
3. **Insert-Check** — Verify what was actually inserted vs. proposed in the dry-run manifest

## Quick Start

```bash
# Full pipeline for upcoming Wednesday (default)
python3 sunday_show_prep.py

# Specific date
python3 sunday_show_prep.py 2026-12-16

# Just massage step only
python3 sunday_show_prep.py --step massage

# Dry-run only (assumes cleaned files exist)
python3 sunday_show_prep.py --step dryrun
```

## What It Does

### Step 1: Massage (`--step massage`)

Looks in `~/JustUsBrothers/Orders/<date>/Shipments/` for:
- **Lunar**: `Shipment_*.csv` or `Lunar-*-Master.csv` → cleans, dedupes, sorts, splits bundles/posters/trades/hardcovers into separate files
- **Penguin**: All `delivery-detail-*.csv` → merges, strips preamble, dedupes by ISBN, splits posters/trades/hardcovers/bundles

Outputs to dated order directory:
- `Lunar-<MMDD>-Master-cleaned.xlsx` (singles only) + `_bundles/_posters/_trades/_hardcovers.xlsx`
- `penguin_<date>_cleaned.xlsx` (issues only) + `_posters/_trades/_hardcovers/_bundles.xlsx`

### Step 2: Dry-Run (`--step dryrun`)

Runs actual Spectacle/Metron API lookups for each item to generate proper CB_* IPNs.
Uses the same code path as Nexus web front end.

For each cleaned file, generates a Batch Ingestion Dry-Run Report xlsx with columns:
- Batch Row ID, Part Name, **IPN** (CB_ format), UPC/Barcode, Retail Price, Discounted Price, Quantity, Publisher, Series, Issue, Variant, Store Date, Metron ID

Output naming convention includes distributor name for easy identification:
- `Batch_Ingestion_DryRun_Report_<timestamp>_lunar.xlsx`
- `Batch_Ingestion_DryRun_Report_<timestamp>_penguin.xlsx`

### Step 3: Insert-Check (`--step insertcheck`)

Compares dry-run manifest against what's actually in production database.
Reports items that were successfully inserted, duplicates skipped, or failed lookups.

## File Structure

```
~/JustUsBrothers/Orders/<YYYY-MM-DD>/
├── Shipments/                    # Raw input files (read-only)
│   ├── Shipment_924633.csv      # Lunar raw export
│   └── delivery-detail-*.csv    # Penguin raw exports (multiple possible)
├── Lunar-1216-Master-cleaned.xlsx       # Massaged output
├── Lunar-1216-bundles.xlsx
├── penguin_2026-12-16_cleaned.xlsx      # Massaged output
├── run4/                        # Dry-run outputs (timestamped subdirs)
│   ├── Batch_Ingestion_DryRun_Report_*_lunar.xlsx
│   └── Batch_Ingestion_DryRun_Report_*_penguin.xlsx
└── insert-check-reports/        # Insert verification reports
    └── *_insert-check.md
```

## Dependencies

- Python 3.8+ with openpyxl (for xlsx styling)
- InvenTree dev environment for dry-run step: `/home/b/Projects/inventree-local/src/backend/.venv/bin/python`
- METRON_USER/METRON_PASS credentials in `/home/b/Sites/justusbrothers.shop/.env`

## Usage Examples

### Full Pipeline (Recommended)
```bash
cd /home/b/.lmstudio/skills/sunday-show-prep
python3 sunday_show_prep.py 2026-12-16
```

This will:
1. Massage both Lunar and Penguin shipments
2. Run dry-runs for all items (~5 min for ~100 items due to Metron rate limiting)
3. Generate manifests ready for insertion

### Just Massage (Fast, No API Calls)
```bash
python3 sunday_show_prep.py --step massage 2026-12-16
```

Use this when you just want cleaned CSVs without running lookups yet.

### Custom Date Range
```bash
# Process multiple dates sequentially
for date in 2026-12-16 2026-12-23; do
    python3 sunday_show_prep.py $date --step massage,dryrun
done
```

## Troubleshooting

**"No Shipments dir found"**  
→ Check that `~/JustUsBrothers/Orders/<date>/Shipments/` exists and contains raw CSV files.

**Metron lookup failures during dry-run**  
→ Verify METRON_USER/METRON_PASS are set in `.env`. Rate limit is ~20 req/min; script uses 3.5s delay between calls by default.

**Missing IPNs in manifest (shows ISBN instead)**  
→ This means the item wasn't found via Metron lookup. Check the Errored sheet in the dry-run report for failure reasons.