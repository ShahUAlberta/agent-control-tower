"""Control 3: executing an approved action.

The approver approves a specific call (tool + exact arguments). The Control Tower
then runs that call itself. The agent never gets a chance to change it after approval.
"""
import json

from governance import guard
from governance.store import Store
from tools.bank_tools import ALL_TOOLS


def approve(store: Store, approval_id: str, approver: str) -> dict:
    req = store.get_approval(approval_id)
    if not req or req["status"] != "pending":
        return {"status": "error", "message": f"{approval_id} is not pending"}
    if store.get_status(req["agent"]) != "active":
        return {"status": "error", "message": f"{req['agent']} is not active; approval not executed"}
    result = ALL_TOOLS[req["tool"]](**json.loads(req["args_json"]))
    clean, _ = guard.screen(result)
    store.decide_approval(approval_id, "approved", approver, clean)
    store.log(trace_id=req["trace_id"], session_id=req["session_id"], agent=req["agent"], step="tool",
              control="C3", verdict="approved", tool=req["tool"],
              detail={"approval_id": approval_id, "approved_by": approver, "result": clean})
    return clean


def reject(store: Store, approval_id: str, approver: str, reason: str = "") -> None:
    req = store.get_approval(approval_id)
    store.decide_approval(approval_id, "rejected", approver)
    store.log(trace_id=req["trace_id"], session_id=req["session_id"], agent=req["agent"], step="tool",
              control="C3", verdict="rejected", tool=req["tool"],
              detail={"approval_id": approval_id, "rejected_by": approver, "reason": reason})
