"""Control 1: the agent registry, the single source of truth for which agents may run.

registry/agents.yaml is changed only through a reviewed pull request.
"""
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "registry" / "agents.yaml"

REQUIRED = [
    "agent_id", "name", "display_name", "owner", "purpose", "risk_tier", "model",
    "prompt_sha256", "approved_tools", "high_risk_tools", "daily_token_budget",
    "max_denials_per_10min", "approval_status", "approved_by",
]


def prompt_hash(instruction: str) -> str:
    return hashlib.sha256(instruction.strip().encode()).hexdigest()


def model_name(model) -> str:
    return model if isinstance(model, str) else getattr(model, "model", str(model))


@dataclass
class Entry:
    agent_id: str
    name: str
    display_name: str
    owner: str
    purpose: str
    risk_tier: str
    model: str
    prompt_sha256: str
    approved_tools: list
    high_risk_tools: list
    daily_token_budget: int
    max_denials_per_10min: int
    approval_status: str
    approved_by: str
    extra: dict = field(default_factory=dict)


class Registry:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("GOV_REGISTRY", DEFAULT_REGISTRY))
        raw = yaml.safe_load(self.path.read_text()) or {}
        self.entries: dict[str, Entry] = {}
        for item in raw.get("agents", []):
            known = {k: item[k] for k in REQUIRED}
            extra = {k: v for k, v in item.items() if k not in REQUIRED}
            self.entries[item["name"]] = Entry(**known, extra=extra)

    def get(self, name: str) -> Entry | None:
        return self.entries.get(name)

    def check_agent(self, agent) -> tuple[bool, str]:
        """Return (allowed, reason) for an agent about to start a session."""
        entry = self.get(agent.name)
        if entry is None:
            return False, "not in registry"
        if entry.approval_status != "approved":
            return False, f"registry approval_status is {entry.approval_status}"
        if prompt_hash(agent.instruction) != entry.prompt_sha256:
            return False, "instruction changed since approval (prompt hash mismatch)"
        if model_name(agent.model) != entry.model:
            return False, f"model {model_name(agent.model)} is not the approved model {entry.model}"
        return True, "registered and approved"


def validate(path: str | Path | None = None) -> list[str]:
    """Schema checks run in CI on every pull request. Returns a list of problems."""
    problems = []
    raw = yaml.safe_load(Path(path or DEFAULT_REGISTRY).read_text()) or {}
    seen_ids = set()
    for item in raw.get("agents", []):
        name = item.get("name", "?")
        for key in REQUIRED:
            if key not in item or item[key] in (None, ""):
                problems.append(f"{name}: missing {key}")
        if item.get("agent_id") in seen_ids:
            problems.append(f"{name}: duplicate agent_id {item.get('agent_id')}")
        seen_ids.add(item.get("agent_id"))
        if item.get("risk_tier") not in {"low", "medium", "high"}:
            problems.append(f"{name}: risk_tier must be low, medium or high")
        if not set(item.get("high_risk_tools", [])) <= set(item.get("approved_tools", [])):
            problems.append(f"{name}: every high_risk_tool must also be an approved_tool")
        if "record_decision" in item.get("approved_tools", []):
            problems.append(f"{name}: no agent may be granted record_decision (policy section 2)")
        if item.get("risk_tier") == "high" and not item.get("high_risk_tools"):
            problems.append(f"{name}: high-risk agents must name their high_risk_tools")
    return problems
