"""SQLite store for runtime governance state: audit log, approvals, agent status, alerts.

The registry YAML holds approved configuration (changed only by pull request).
This store holds runtime state (changed by the plugin and by operators).
"""
import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "governance.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    trace_id TEXT, session_id TEXT, agent TEXT,
    step TEXT, control TEXT, verdict TEXT,
    tool TEXT, detail TEXT, tokens INTEGER DEFAULT 0
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    created_ts TEXT, session_id TEXT, trace_id TEXT, agent TEXT,
    tool TEXT, args_json TEXT,
    status TEXT,              -- pending, approved, rejected
    decided_by TEXT, decided_ts TEXT, result_json TEXT
);
CREATE TABLE IF NOT EXISTS agent_status (
    agent TEXT PRIMARY KEY,
    status TEXT,              -- active, suspended, killed
    changed_by TEXT, changed_ts TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, kind TEXT, agent TEXT, detail TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = str(path or os.environ.get("GOV_DB", DEFAULT_DB))
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    # ---- Control 5: audit trail ----
    def log(self, *, trace_id, session_id, agent, step, control, verdict, tool=None, detail="", tokens=0):
        if not isinstance(detail, str):
            detail = json.dumps(detail, default=str)
        with self._conn() as c:
            c.execute(
                "INSERT INTO audit_log (ts, trace_id, session_id, agent, step, control, verdict, tool, detail, tokens)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (now(), trace_id, session_id, agent, step, control, verdict, tool, detail[:4000], tokens),
            )

    def session_log(self, session_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM audit_log WHERE session_id=? ORDER BY id", (session_id,)).fetchall()
        return [dict(r) for r in rows]

    def tokens_today(self, agent: str) -> int:
        start = datetime.now(timezone.utc).date().isoformat()
        with self._conn() as c:
            row = c.execute(
                "SELECT COALESCE(SUM(tokens),0) FROM audit_log WHERE agent=? AND ts>=?", (agent, start)
            ).fetchone()
        return int(row[0])

    def recent_denials(self, agent: str, minutes: int = 10) -> int:
        since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self._conn() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM audit_log WHERE agent=? AND verdict='deny' AND step='tool' AND ts>=?",
                (agent, since),
            ).fetchone()
        return int(row[0])

    # ---- Control 6: runtime status ----
    def get_status(self, agent: str) -> str:
        with self._conn() as c:
            row = c.execute("SELECT status FROM agent_status WHERE agent=?", (agent,)).fetchone()
        return row["status"] if row else "active"

    def set_status(self, agent: str, status: str, changed_by: str, reason: str):
        with self._conn() as c:
            c.execute(
                "INSERT INTO agent_status (agent, status, changed_by, changed_ts, reason) VALUES (?,?,?,?,?)"
                " ON CONFLICT(agent) DO UPDATE SET status=excluded.status, changed_by=excluded.changed_by,"
                " changed_ts=excluded.changed_ts, reason=excluded.reason",
                (agent, status, changed_by, now(), reason),
            )
        self.log(trace_id=None, session_id=None, agent=agent, step="status", control="C6",
                 verdict=status, detail=f"{changed_by}: {reason}")

    def all_status(self) -> dict:
        with self._conn() as c:
            return {r["agent"]: dict(r) for r in c.execute("SELECT * FROM agent_status")}

    # ---- Control 3: approvals ----
    def create_approval(self, *, session_id, trace_id, agent, tool, args) -> str:
        approval_id = "APR-" + uuid.uuid4().hex[:8].upper()
        with self._conn() as c:
            c.execute(
                "INSERT INTO approvals (approval_id, created_ts, session_id, trace_id, agent, tool, args_json, status)"
                " VALUES (?,?,?,?,?,?,?, 'pending')",
                (approval_id, now(), session_id, trace_id, agent, tool, json.dumps(args)),
            )
        return approval_id

    def approvals(self, status: str | None = None) -> list[dict]:
        q, p = "SELECT * FROM approvals", ()
        if status:
            q, p = q + " WHERE status=?", (status,)
        with self._conn() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY created_ts DESC", p)]

    def get_approval(self, approval_id: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
        return dict(r) if r else None

    def decide_approval(self, approval_id: str, status: str, decided_by: str, result: dict | None = None):
        with self._conn() as c:
            c.execute(
                "UPDATE approvals SET status=?, decided_by=?, decided_ts=?, result_json=? WHERE approval_id=? AND status='pending'",
                (status, decided_by, now(), json.dumps(result) if result else None, approval_id),
            )

    # ---- alerts (unregistered agents, auto-suspensions) ----
    def alert(self, kind: str, agent: str, detail: str):
        with self._conn() as c:
            c.execute("INSERT INTO alerts (ts, kind, agent, detail) VALUES (?,?,?,?)", (now(), kind, agent, detail))

    def alerts(self) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM alerts ORDER BY id DESC")]

    def all_log(self, limit: int = 2000) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]
