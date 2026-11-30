"""CI gate: fail the pull request if the registry breaks a rule, or if an
approved agent's live prompt no longer matches its approved hash.

Run: python scripts/validate_registry.py
"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from governance.registry import Registry, prompt_hash, validate  # noqa: E402

problems = validate()
for entry in Registry().entries.values():
    if entry.approval_status != "approved":
        continue  # in-review entries are allowed before their code exists
    try:
        agent = importlib.import_module(f"agents.{entry.name}.agent").build_agent()
    except ModuleNotFoundError:
        problems.append(f"{entry.name}: registered but no agent code found")
        continue
    if prompt_hash(agent.instruction) != entry.prompt_sha256:
        problems.append(f"{entry.name}: agent instruction changed but registry hash was not updated")

if problems:
    print("Registry check FAILED:")
    for p in problems:
        print(f"  - {p}")
    sys.exit(1)
print("Registry check passed.")
