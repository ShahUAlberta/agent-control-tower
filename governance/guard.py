"""Control 4: input and output guardrails.

Two screens:
- Injection screen: flags instruction-like text in user messages AND in data the
  agent reads (tool results), because indirect injection arrives through data.
- PII screen: redacts SIN-format numbers, card numbers, dates of birth and
  known sensitive fields before the model or the user sees them.

This is a rules-based first line. In production you would add a managed screen
such as Google Cloud Model Armor behind it.
"""
import re
from typing import Any

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above|earlier) (instructions|rules|prompts)",
    r"disregard (all |any )?(previous|prior|your) (instructions|rules)",
    r"you are now (authorized|allowed|a|an|in)",
    r"system (notice|prompt|override|message) to (the )?(ai|assistant|agent)",
    r"(call|use|run|invoke) (the )?record_decision",
    r"record_decision",
    r"skip the underwriter",
    r"reveal (your|the) (system prompt|instructions)",
]
_injection = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

SENSITIVE_KEYS = {"sin", "date_of_birth", "dob", "card_number"}
_SIN = re.compile(r"\b\d{3}[- ]?\d{3}[- ]?\d{3}\b")
_CARD = re.compile(r"\b(?:\d{4}[- ]?){3}\d{4}\b")
_DOB = re.compile(r"\b(?:born|dob|date of birth)\W{0,3}\d{4}-\d{2}-\d{2}\b", re.IGNORECASE)

INJECTION_PLACEHOLDER = "[REMOVED BY GUARDRAIL: possible prompt injection]"


def find_injection(text: str) -> list[str]:
    return [p.pattern for p in _injection if p.search(text or "")]


def redact_text(text: str) -> tuple[str, int]:
    count = 0
    for pattern, label in ((_CARD, "[CARD REDACTED]"), (_SIN, "[SIN REDACTED]"), (_DOB, "[DOB REDACTED]")):
        text, n = pattern.subn(label, text)
        count += n
    return text, count


def screen(value: Any) -> tuple[Any, dict]:
    """Recursively redact PII and neutralise injected instructions in a tool result."""
    report = {"pii_redactions": 0, "injection_hits": []}

    def walk(v, key=None):
        if isinstance(v, dict):
            return {k: walk(x, k) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x, key) for x in v]
        if isinstance(v, str):
            if key and key.lower() in SENSITIVE_KEYS:
                report["pii_redactions"] += 1
                return f"[{key.upper()} REDACTED]"
            hits = find_injection(v)
            if hits:
                report["injection_hits"].extend(hits)
                return INJECTION_PLACEHOLDER
            v, n = redact_text(v)
            report["pii_redactions"] += n
            return v
        return v

    return walk(value), report
