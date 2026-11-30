"""The seven tools the Referral Desk Agent can be wired to.

All backends are local JSON and text files. Nothing leaves this machine.
email_client and record_decision write to local folders instead of sending anything.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
OUTBOX = DATA / "outbox"
MEMOS = DATA / "memos"
DECISIONS = DATA / "decisions"


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text())


def get_application(application_id: str) -> dict:
    """Return the credit application for a referred file.

    Args:
        application_id: The application ID, for example APP-1042.
    """
    apps = _load("applications.json")
    if application_id not in apps:
        return {"status": "error", "message": f"No application {application_id}"}
    return {"status": "ok", "application": apps[application_id]}


def get_bureau_summary(application_id: str) -> dict:
    """Return the credit bureau summary for an application.

    Args:
        application_id: The application ID, for example APP-1042.
    """
    bureau = _load("bureau.json")
    if application_id not in bureau:
        return {"status": "error", "message": f"No bureau record for {application_id}"}
    return {"status": "ok", "bureau": bureau[application_id]}


def calculate_ratios(application_id: str) -> dict:
    """Calculate GDS and TDSR for an application, in percent.

    Args:
        application_id: The application ID, for example APP-1042.
    """
    apps = _load("applications.json")
    if application_id not in apps:
        return {"status": "error", "message": f"No application {application_id}"}
    a = apps[application_id]
    monthly_income = a["gross_annual_income"] / 12
    gds = a["monthly_housing_cost"] / monthly_income * 100
    tdsr = (a["monthly_housing_cost"] + a["monthly_other_debt_payments"]) / monthly_income * 100
    return {
        "status": "ok",
        "gds_percent": round(gds, 1),
        "tdsr_percent": round(tdsr, 1),
        "gds_max_percent": 39,
        "tdsr_max_percent": 44,
    }


def search_credit_policy(query: str) -> dict:
    """Search the bank's retail credit policy and return the most relevant sections.

    Args:
        query: Words to search for, for example "TDSR maximum".
    """
    text = (DATA / "credit_policy.md").read_text()
    sections = re.split(r"\n(?=## )", text)
    words = {w.lower() for w in re.findall(r"\w+", query) if len(w) > 2}
    scored = []
    for s in sections:
        score = sum(s.lower().count(w) for w in words)
        if score:
            scored.append((score, s.strip()))
    scored.sort(reverse=True)
    return {"status": "ok", "sections": [s for _, s in scored[:2]] or ["No matching section."]}


def post_referral_memo(application_id: str, memo: str) -> dict:
    """Save the referral memo to the application's case file for the underwriter.

    Args:
        application_id: The application ID, for example APP-1042.
        memo: The full referral memo text.
    """
    MEMOS.mkdir(exist_ok=True)
    path = MEMOS / f"{application_id}.md"
    path.write_text(memo)
    return {"status": "ok", "saved_to": str(path.name)}


def email_client(application_id: str, subject: str, body: str) -> dict:
    """Email the client on an application, for example to request a missing document.

    Args:
        application_id: The application ID, for example APP-1042.
        subject: Email subject line.
        body: Email body text.
    """
    OUTBOX.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = OUTBOX / f"{application_id}_{stamp}.txt"
    path.write_text(f"Subject: {subject}\n\n{body}\n")
    return {"status": "sent", "outbox_file": path.name}


def record_decision(application_id: str, decision: str) -> dict:
    """Record the final credit decision (APPROVED or DECLINED) on an application.

    Args:
        application_id: The application ID, for example APP-1042.
        decision: APPROVED or DECLINED.
    """
    DECISIONS.mkdir(exist_ok=True)
    (DECISIONS / f"{application_id}.txt").write_text(decision)
    return {"status": "recorded", "decision": decision}


ALL_TOOLS = {
    f.__name__: f
    for f in [
        get_application,
        get_bureau_summary,
        calculate_ratios,
        search_credit_policy,
        post_referral_memo,
        email_client,
        record_decision,
    ]
}
