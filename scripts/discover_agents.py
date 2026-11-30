"""Find agents in the wild: agent code or runtime activity with no registry entry.

Run: python scripts/discover_agents.py
Schedule it nightly. In a real bank the same idea scans platform admin APIs
(Gemini Enterprise, Copilot, Rovo) for agents nobody registered.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from governance.registry import Registry  # noqa: E402
from governance.store import Store  # noqa: E402

registry, store = Registry(), Store()
known = set(registry.entries)

in_code = {p.parent.name for p in (ROOT / "agents").glob("*/agent.py")}
in_logs = {r["agent"] for r in store.all_log(100000) if r["agent"]}

findings = []
for name in sorted(in_code - known):
    findings.append((name, "agent code exists with no registry entry"))
for name in sorted(in_logs - known):
    findings.append((name, "agent tried to run with no registry entry"))
for name, entry in registry.entries.items():
    if entry.approval_status == "approved" and name not in in_code:
        findings.append((name, "approved in registry but no code found (stale entry?)"))

for name, finding in findings:
    store.alert("discovery", name, finding)
    print(f"  {name}: {finding}")
print(f"{len(findings)} finding(s).")
