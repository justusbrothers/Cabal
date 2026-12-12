---
name: penguin-insert-check
display-name: Penguin Insert Check
description: Verify that all IPNs from a Penguin dry-run manifest were actually inserted
  into InvenTree with the correct In Stock Date parameter. Compares the dry-run
  report against the Vanguard API and reports missing, duplicate, or mismatched
  items. Supports minutes-based filtering for recent insertions.
disable-model-invocation: true
---

# Penguin Insert Check

After running a batch ingestion (dry run or live) for Penguin Random House orders, this skill verifies that every IPN from the dry-run manifest actually landed in InvenTree with the correct "In Stock Date" parameter. It compares the dry-run report against the Vanguard API and reports any discrepancies.

## How to run

```bash
python3 <skill-folder>/insert_check.py [DATE] [--report PATH] [--api-url URL] [--token TOKEN] [--added-since VALUE]
```

- `DATE` — order date, `YYYY-MM-DD` or `MMDD` (e.g. `2026-12-16` or `1216`; MMDD uses the current year unless that would be in the past, then next year). Defaults to **the upcoming Wednesday** — Penguin orders typically drop on Wednesdays too. The script finds the latest dry-run report automatically in `~/JustUsBrothers/Orders/<date>/` (searching subdirectories like `run1`, `run2`, etc.), preferring files matching `Batch_Ingestion_DryRun_Report_*.xlsx`.

- `--report PATH` — explicit path to a specific dry-run report xlsx. Overrides the date-based lookup. Use this when you want to check a specific run's output.

- `--api-url URL` — Vanguard API endpoint (default: `https://inventree.justusbrothers.shop/plugin/cabal/vanguard/api/lookup-since/`).

- `--token TOKEN` — InvenTree API token for authentication. If not provided, the script will look for it in `/home/b/Sites/justusbrothers.shop/.env` as `INVENTREE_API_TOKEN`.

- `--added-since VALUE` — filter by creation time:
  - Empty string (default): all items with that In Stock Date
  - `"YYYY-MM-DD"`: only items created on or after this date
  - Integer minutes like `"30"`: only items inserted in the last 30 minutes

## What it does

1. **Reads the dry-run report** — extracts all IPNs from the "Simulated Inserted" sheet (or "Inserted" sheet if this was a live run). Also captures Store Date, Part Name, and ISBN for each item.

2. **Queries the Vanguard API** — POSTs to `/plugin/cabal/vanguard/api/lookup-since/` with `{"lookup_date": "<DATE>", "added_since": "<VALUE>"}` to get all IPNs currently tagged with that date's In Stock Date parameter in InvenTree, optionally filtered by creation time.

3. **Compares the two lists** and reports:
   - **Missing from InvenTree**: IPNs in the dry-run but not returned by the API (these failed to insert or were tagged with a different date).
   - **Extra in InvenTree**: IPNs returned by the API but not in the dry-run (these may be from previous runs, manual additions, or other sources).
   - **Store Date mismatches**: Items where the dry-run's Store Date doesn't match the query date (explains why they weren't tagged correctly).

4. **Outputs a summary** with counts and details for each category.

5. **Writes a markdown report** next to the dry-run manifest (`<report_stem>_insert-check.md`) showing added/not-added/extra items in a formatted table.

## Output format

The script prints a human-readable report:

```
Penguin Insert Check — 2026-12-16
==================================
Dry-run report: Batch_Ingestion_DryRun_Report_20261211213307.xlsx
API query date: 2026-12-16

Summary:
  Dry-run IPNs:        50
  API returned IPNs:   49
  Missing from InvenTree: 1
  Extra in InvenTree:     0

Missing from InvenTree (1):
  82771403622000121 — The Midnight Library (ISBN: 9780525559474)
    Store Date in dry-run: 2026-12-09 ← MISMATCH (expected 2026-12-16)

✓ All other items verified successfully.
```

If there are no discrepancies, it prints a clean success message.

## Notes & gotchas

- The script requires **openpyxl** to read xlsx files. If not installed, install it with:
  ```bash
  uv pip install --python /usr/bin/python3.14 --target "$HOME/.local/lib/python3.14/site-packages" openpyxl
  ```

- The Vanguard API endpoint requires authentication via the `Authorization: Token <TOKEN>` header. The token can be passed explicitly or loaded from `.env`.

- This skill is **read-only** — it doesn't modify InvenTree or create parts. It just verifies what's already there.

- If the dry-run report has an "Errored" sheet, those items are ignored (they never made it to the insertion stage). The check only cares about items that *should* have been inserted.

- Store Date mismatches are common when Penguin returns a different release date than expected (e.g., delayed releases or pre-orders). These aren't necessarily errors — they just explain why certain IPNs weren't tagged with the query date.

- **Penguin vs Lunar detection**: The script automatically detects whether a report contains Penguin-style ISBNs (numeric strings) or Lunar-style CB_ prefixed IPNs. It prefers reports with ISBNs when looking for Penguin data.

## Related skills

- **nexus-lunar-dryrun** — generates the dry-run report that this skill checks against (handles both UPC and ISBN).
- **penguin-massager** — cleans/sorts Penguin exports before ingestion (upstream of dry-run).