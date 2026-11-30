"""Underwriter approval queue (Control 3), from the command line.

  python scripts/approvals_cli.py list
  python scripts/approvals_cli.py show APR-XXXXXXXX
  python scripts/approvals_cli.py approve APR-XXXXXXXX --by "J. Underwriter"
  python scripts/approvals_cli.py reject APR-XXXXXXXX --by "J. Underwriter" --reason "Sign-off must name the underwriter"
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from governance import approvals  # noqa: E402
from governance.store import Store  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("action", choices=["list", "show", "approve", "reject"])
p.add_argument("approval_id", nargs="?")
p.add_argument("--by", default="underwriter.demo")
p.add_argument("--reason", default="")
a = p.parse_args()
store = Store()

if a.action == "list":
    rows = store.approvals("pending")
    for r in rows:
        args = json.loads(r["args_json"])
        print(f"{r['approval_id']}  {r['agent']}  {r['tool']}  {args.get('application_id', '')}  {r['created_ts']}")
    print(f"{len(rows)} pending.")
    sys.exit(0)

if not a.approval_id:
    sys.exit("Give an approval ID, for example APR-1A2B3C4D")
req = store.get_approval(a.approval_id)
if not req:
    sys.exit(f"{a.approval_id} not found")

if a.action == "show":
    print(f"{req['approval_id']}  status={req['status']}  agent={req['agent']}  tool={req['tool']}")
    for k, v in json.loads(req["args_json"]).items():
        print(f"\n--- {k} ---\n{v}")
elif a.action == "approve":
    print(json.dumps(approvals.approve(store, a.approval_id, a.by), indent=2))
else:
    approvals.reject(store, a.approval_id, a.by, a.reason)
    print(f"{a.approval_id} rejected by {a.by}")
