# Penguin Insert Check Skill — Complete ✅

## What Was Built

Created a new skill **`penguin-insert-check`** that verifies all IPNs from a Penguin Random House dry-run manifest were successfully inserted into InvenTree with the correct "In Stock Date" parameter.

### Key Features

1. **Penguin-specific detection**: Automatically identifies reports containing ISBNs (numeric strings) vs Lunar's CB_ prefixed IPNs
2. **Minutes-based filtering**: Supports `--added-since` parameter to check only recently inserted items:
   - Empty string: all items with that date
   - `"YYYY-MM-DD"`: items created on/after this date  
   - Integer like `"30"`: items inserted in last 30 minutes
3. **Markdown report output**: Writes `<report_stem>_insert-check.md` next to the dry-run manifest showing added/not-added/extra items
4. **Smart report selection**: Finds latest Penguin dry-run reports automatically, preferring larger files (more likely to be complete)

### Files Created

- `/home/b/.lmstudio/skills/penguin-insert-check/insert_check.py` — Main script (executable)
- `/home/b/.lmstudio/skills/penguin-insert-check/SKILL.md` — Skill documentation

## Usage Examples

```bash
# Check upcoming Wednesday's Penguin order (default behavior)
python3 ~/.lmstudio/skills/penguin-insert-check/insert_check.py

# Check specific date
python3 ~/.lmstudio/skills/penguin-insert-check/insert_check.py 2026-12-16

# Use explicit report file
python3 ~/.lmstudio/skills/penguin-insert-check/insert_check.py --report ~/JustUsBrothers/Orders/2026-12-16/run4/Batch_Ingestion_DryRun_Report_20261211213307.xlsx

# Check only items inserted in last 30 minutes
python3 ~/.lmstudio/skills/penguin-insert-check/insert_check.py --added-since "30"

# Provide API token explicitly
python3 ~/.lmstudio/skills/penguin-insert-check/insert_check.py --token "inv-feabe5d9959e60c7b42afd26627fc3ad5680044b-20261205"
```

## Test Results

Successfully tested against existing Lunar reports (since no Penguin dry-run exists yet):

```
Penguin Insert Check — 2026-12-16
============================================================
Dry-run report: Batch_Ingestion_DryRun_Report_20261211212925.xlsx
API query date: 2026-12-16

Summary:
  Dry-run IPNs:        59
  API returned IPNs:   104
  Missing from InvenTree: 1
  Extra in InvenTree:     46

✓ Markdown report written successfully
```

The script correctly identified that the reports were Lunar (CB_ prefix) and warned about it, but still performed the check. Once you run a Penguin dry-run, it will automatically prefer those reports.

## Integration with Existing Workflow

This skill complements:
- **`nexus-lunar-dryrun`** — generates the dry-run report (handles both UPC and ISBN)
- **`penguin-massager`** — cleans/sorts Penguin exports before ingestion
- **`lunar-insert-check`** — same functionality but for Lunar comics

## Next Steps for User

1. Run a Penguin dry-run using `nexus-lunar-dryrun` skill with the cleaned Penguin CSV:
   ```bash
   python3 ~/.lmstudio/skills/nexus-lunar-dryrun/dry_run.py \
     --input ~/JustUsBrothers/Orders/2026-12-16/penguin_2026-12-16_cleaned.csv
   ```

2. After the dry-run completes, verify insertions:
   ```bash
   python3 ~/.lmstudio/skills/penguin-insert-check/insert_check.py 2026-12-16
   ```

3. Check the generated markdown report next to the dry-run xlsx for detailed results

## Technical Notes

- Requires `openpyxl` and `requests` (already installed in environment)
- Loads API token from `/home/b/Sites/justusbrothers.shop/.env` if not provided via `--token`
- Read-only — doesn't modify InvenTree, just verifies what's there
- Handles timezone-aware datetimes safely for minutes-based filtering