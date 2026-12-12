#!/usr/bin/env python3
"""Sunday Show Prep — Complete automation pipeline for Lunar + Penguin comic orders.

Orchestrates the full workflow: massage → dry-run → insert-check.

Usage:
  python3 sunday_show_prep.py [DATE] [--step STEP] [--input DIR]

Steps (comma-separated, applied in order):
  massage     Clean up raw shipment CSVs from both distributors
  dryrun      Run Spectacle lookups to generate CB_* IPNs  
  insertcheck Compare dry-run manifest against production database

Examples:
  python3 sunday_show_prep.py                    # Full pipeline for upcoming Wednesday
  python3 sunday_show_prep.py 2026-12-16         # Specific date, full pipeline
  python3 sunday_show_prep.py --step massage     # Just massage step only
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path


def next_wednesday(today=None):
    """The upcoming Wednesday (today itself if today is a Wednesday)."""
    today = today or date.today()
    return today + timedelta(days=(2 - today.weekday()) % 7)


def normalize_date(s):
    """Normalize date string to YYYY-MM-DD format."""
    s = s.strip()
    
    # Already ISO format?
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    
    # MMDD or MDD format?
    m = re.fullmatch(r"(\d{1,2})(\d{2})", s)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        y = date.today().year
        iso_date = f"{y}-{month:02d}-{day:02d}"
        # If that would be in the past, use next year
        if iso_date < date.today().isoformat():
            y += 1
            iso_date = f"{y}-{month:02d}-{day:02d}"
        return iso_date
    
    raise SystemExit(f"FATAL: unrecognized date '{s}' — use YYYY-MM-DD or MMDD")


def find_shipments_dir(order_dir):
    """Find the Shipments subdirectory within an order directory."""
    shipments = Path(order_dir) / "Shipments"
    if not shipments.is_dir():
        sys.exit(f"FATAL: No Shipments dir found at {shipments}")
    return str(shipments)


def run_massager(script_path, args_list):
    """Run a massager script with given arguments."""
    cmd = [sys.executable, script_path] + args_list
    print(f"\n{'='*60}")
    print(f"Running: {' '.join(cmd)}")
    print(f"{'='*60}\n")
    
    result = subprocess.run(cmd, capture_output=False)
    if result.returncode != 0:
        sys.exit(f"FATAL: {script_path} failed with exit code {result.returncode}")


def step_massage(order_date, shipments_dir):
    """Step 1: Massage both Lunar and Penguin shipments."""
    print("\n" + "="*60)
    print("STEP 1: MASSAGE")
    print("="*60)
    
    # Get script paths (they should be in the same directory as this script)
    skill_dir = Path(__file__).parent
    
    # Find Lunar shipment file (Shipment_*.csv or Lunar-*-Master.csv)
    shipments_path = Path(shipments_dir)
    lunar_files = list(shipments_path.glob("Shipment_*.csv")) + list(shipments_path.glob("Lunar-*-Master.csv"))
    
    if not lunar_files:
        sys.exit(f"FATAL: No Lunar shipment file found in {shipments_dir} (expected Shipment_*.csv or Lunar-*-Master.csv)")
    
    lunar_input = str(lunar_files[0])
    print(f"Found Lunar input: {lunar_input}")
    
    # Run Lunar massager with dedupe,strip,sort,split operations
    lunar_script = skill_dir / "massager.py"
    if not lunar_script.exists():
        sys.exit(f"FATAL: Lunar massager not found at {lunar_script}")
    
    run_massager(str(lunar_script), [order_date, "--op", "dedupe,strip,sort,split", "--input", lunar_input])
    
    # Run Penguin massager  
    penguin_script = skill_dir / "penguin_massager.py"
    if not penguin_script.exists():
        sys.exit(f"FATAL: Penguin massager not found at {penguin_script}")
    
    run_massager(str(penguin_script), ["--date", order_date, "--shipments", shipments_dir])


def step_dryrun(order_date, order_dir):
    """Step 2: Run dry-runs for both distributors."""
    print("\n" + "="*60)
    print("STEP 2: DRY-RUN")
    print("="*60)
    
    # Find the nexus-lunar-dryrun skill
    dryrun_skill = Path.home() / ".lmstudio/skills/nexus-lunar-dryrun"
    if not dryrun_skill.is_dir():
        sys.exit(f"FATAL: nexus-lunar-dryrun skill not found at {dryrun_skill}")
    
    # Use dev venv python for Django setup
    venv_python = "/home/b/Projects/inventree-local/src/backend/.venv/bin/python"
    if not Path(venv_python).exists():
        sys.exit(f"FATAL: Dev venv python not found at {venv_python}")
    
    # Find cleaned files
    lunar_cleaned = list(Path(order_dir).glob("Lunar-*-Master-cleaned.xlsx"))
    penguin_cleaned = list(Path(order_dir).glob("penguin_*_cleaned.xlsx"))
    
    if not lunar_cleaned and not penguin_cleaned:
        sys.exit(f"FATAL: No cleaned files found in {order_dir}. Run massage step first.")
    
    # Create run directory with timestamp
    from datetime import datetime
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    run_dir = Path(order_dir) / f"run{ts}"
    run_dir.mkdir(exist_ok=True)
    
    print(f"\nDry-run outputs will go to: {run_dir}")
    
    # Run Lunar dry-run if file exists
    if lunar_cleaned:
        print("\n--- LUNAR DRY-RUN ---")
        cmd = [venv_python, str(dryrun_skill / "nexus_dryrun.py"), order_date, 
               "--input", str(lunar_cleaned[0]), "--outdir", str(run_dir)]
        result = subprocess.run(cmd)
        if result.returncode != 0:
            print(f"WARNING: Lunar dry-run failed (exit code {result.returncode})")
    
    # Run Penguin dry-run if file exists
    if penguin_cleaned:
        print("\n--- PENGUIN DRY-RUN ---")
        cmd = [venv_python, str(dryrun_skill / "nexus_dryrun.py"), order_date,
               "--input", str(penguin_cleaned[0]), "--outdir", str(run_dir)]
        result = subprocess.run(cmd)
        if result.returncode != 0:
            print(f"WARNING: Penguin dry-run failed (exit code {result.returncode})")


def step_insertcheck(order_date, order_dir):
    """Step 3: Run insert-check for both distributors."""
    print("\n" + "="*60)
    print("STEP 3: INSERT-CHECK")
    print("="*60)
    
    # Find the latest run directory
    run_dirs = sorted(Path(order_dir).glob("run*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not run_dirs:
        sys.exit(f"FATAL: No run directories found in {order_dir}. Run dry-run step first.")
    
    latest_run = run_dirs[0]
    print(f"\nUsing most recent run directory: {latest_run}")
    
    # Find insert-check skills
    lunar_check = Path.home() / ".lmstudio/skills/lunar-insert-check"
    penguin_check = Path.home() / ".lmstudio/skills/penguin-insert-check"
    
    if not lunar_check.is_dir():
        sys.exit(f"FATAL: lunar-insert-check skill not found at {lunar_check}")
    if not penguin_check.is_dir():
        sys.exit(f"FATAL: penguin-insert-check skill not found at {penguin_check}")
    
    # Run both insert checks
    for check_skill, distributor in [(lunar_check, "LUNAR"), (penguin_check, "PENGUIN")]:
        print(f"\n--- {distributor} INSERT-CHECK ---")
        
        # Find the manifest file
        manifests = list(latest_run.glob(f"Batch_Ingestion_DryRun_Report_*_{distributor.lower()}.xlsx"))
        if not manifests:
            print(f"No {distributor} manifest found in {latest_run}, skipping...")
            continue
        
        manifest_path = manifests[0]
        print(f"Manifest: {manifest_path}")
        
        # Run the insert check script
        cmd = [sys.executable, str(check_skill / "insert_check.py"), 
               "--manifest", str(manifest_path), "--date", order_date]
        result = subprocess.run(cmd)
        
        if result.returncode != 0:
            print(f"WARNING: {distributor} insert-check failed (exit code {result.returncode})")


def main():
    parser = argparse.ArgumentParser(
        description="Sunday Show Prep — Complete automation pipeline for comic orders",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument("date", nargs="?", default=None,
                       help="Order date: YYYY-MM-DD or MMDD (default: upcoming Wednesday)")
    parser.add_argument("--step", dest="steps", default="massage,dryrun,insertcheck",
                       help="Comma-separated steps to run (default: all)")
    parser.add_argument("--input", dest="shipments_dir", default=None,
                       help="Explicit Shipments directory path")
    
    args = parser.parse_args()
    
    # Determine order date
    if args.date:
        order_date = normalize_date(args.date)
    else:
        order_date = next_wednesday().isoformat()
    
    print(f"\n{'='*60}")
    print(f"SUNDAY SHOW PREP — {order_date}")
    print(f"{'='*60}")
    
    # Determine order directory
    orders_root = Path.home() / "JustUsBrothers/Orders"
    order_dir = orders_root / order_date
    
    if not order_dir.is_dir():
        sys.exit(f"FATAL: Order directory does not exist: {order_dir}")
    
    print(f"Order directory: {order_dir}")
    
    # Find shipments directory
    if args.shipments_dir:
        shipments_dir = args.shipments_dir
    else:
        shipments_dir = find_shipments_dir(order_dir)
    
    print(f"Shipments directory: {shipments_dir}")
    
    # Parse steps
    steps = [s.strip().lower() for s in args.steps.split(",")]
    valid_steps = {"massage", "dryrun", "insertcheck"}
    
    invalid = set(steps) - valid_steps
    if invalid:
        sys.exit(f"FATAL: Invalid step(s): {', '.join(invalid)}. Valid steps: {', '.join(valid_steps)}")
    
    # Run requested steps in order
    for step in ["massage", "dryrun", "insertcheck"]:  # Always run in this order
        if step not in steps:
            continue
            
        print(f"\n>>> Running step: {step.upper()}")
        
        try:
            if step == "massage":
                step_massage(order_date, shipments_dir)
            elif step == "dryrun":
                step_dryrun(order_date, str(order_dir))
            elif step == "insertcheck":
                step_insertcheck(order_date, str(order_dir))
        except Exception as e:
            print(f"\nERROR in {step} step: {e}")
            import traceback
            traceback.print_exc()
            sys.exit(1)
    
    print("\n" + "="*60)
    print("PIPELINE COMPLETE")
    print("="*60)


if __name__ == "__main__":
    main()