"""Print the audit trail (Control 5) for one session, or the latest session.

  python scripts/show_session.py            # latest session
  python scripts/show_session.py <session_id>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from governance.store import Store  # noqa: E402

store = Store()
if len(sys.argv) > 1:
    sid = sys.argv[1]
else:
    latest = [r for r in store.all_log(5000) if r["session_id"]]
    if not latest:
        sys.exit("Audit log is empty.")
    sid = latest[0]["session_id"]

rows = store.session_log(sid)
# approvals decided later are logged under the same session_id, so they appear here too
print(f"session {sid}: {len(rows)} audit rows\n")
for r in rows:
    tool = f" {r['tool']}" if r["tool"] else ""
    print(f"{r['ts']}  {r['control']:<3} {r['verdict']:<9} {r['step']}{tool}")
    print(f"    {(r['detail'] or '')[:220]}")
