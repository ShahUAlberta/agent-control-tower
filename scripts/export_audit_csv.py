"""Export the audit log to CSV, for loading into BigQuery (optional step).

Run: python scripts/export_audit_csv.py
Then: bq load --autodetect --source_format=CSV control_tower.audit_log audit_log.csv
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from governance.store import Store  # noqa: E402

rows = list(reversed(Store().all_log(1_000_000)))
out = ROOT / "audit_log.csv"
with out.open("w", newline="") as f:
    if rows:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
print(f"Wrote {len(rows)} rows to {out.name}")
