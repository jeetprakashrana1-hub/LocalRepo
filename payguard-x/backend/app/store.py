"""Persistent SQLite store for PayGuard X.

All records are synthetic. The audit table is an append-only hash chain written
inside an IMMEDIATE transaction so concurrent writers cannot fork the chain.
"""
import hashlib
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = os.getenv(
    "PAYGUARD_DB", str(Path(__file__).resolve().parents[1] / "payguard.sqlite3")
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def db(path=None) -> sqlite3.Connection:
    """Open the SQLite database in autocommit mode; callers manage transactions."""
    connection = sqlite3.connect(path or DB_PATH, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(
  id TEXT PRIMARY KEY, vendor_id TEXT, request_id TEXT, requester TEXT,
  requested_account TEXT, status TEXT, risk_score INTEGER, risk_level TEXT,
  identity_ok INTEGER, document_ok INTEGER, vms_account TEXT, pos_account TEXT,
  action_state TEXT, decision TEXT, created_at TEXT, updated_at TEXT,
  idempotency_key TEXT UNIQUE,
  identity_ref TEXT, document_ref TEXT
);
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, actor TEXT, event TEXT,
  detail TEXT, created_at TEXT, previous_hash TEXT, event_hash TEXT
);
CREATE TABLE IF NOT EXISTS tool_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, system TEXT,
  attempt INTEGER, outcome TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS approvals(
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL, reviewer TEXT NOT NULL,
  reason TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, kind TEXT NOT NULL,
  ref TEXT, declared INTEGER NOT NULL, status TEXT NOT NULL, detail TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_runs(
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL, status TEXT NOT NULL,
  plan TEXT, context TEXT, trace TEXT, handoffs TEXT, summary TEXT,
  error TEXT, started_at TEXT NOT NULL, completed_at TEXT
);
CREATE TABLE IF NOT EXISTS memory(
  id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, vendor_id TEXT,
  case_id TEXT, lesson TEXT NOT NULL, tags TEXT, created_at TEXT NOT NULL
);
"""

# Columns added after the first schema version; applied to pre-existing databases.
MIGRATIONS = [
    ("cases", "identity_ref", "TEXT"),
    ("cases", "document_ref", "TEXT"),
]


def init_db(path=None) -> None:
    with db(path) as connection:
        connection.executescript(SCHEMA)
        for table, column, ddl in MIGRATIONS:
            columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def audit(case_id, actor, event, detail, path=None) -> int:
    """Append one hash-chained audit event atomically and return its sequence."""
    connection = db(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        previous_row = connection.execute(
            "SELECT event_hash FROM audit ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        previous = previous_row["event_hash"] if previous_row else "GENESIS"
        created = now()
        payload = "|".join(
            [str(case_id or ""), actor, event, detail, created, previous]
        )
        event_hash = hashlib.sha256(payload.encode()).hexdigest()
        cursor = connection.execute(
            "INSERT INTO audit(case_id,actor,event,detail,created_at,previous_hash,event_hash)"
            " VALUES(?,?,?,?,?,?,?)",
            (case_id, actor, event, detail, created, previous, event_hash),
        )
        connection.execute("COMMIT")
        return int(cursor.lastrowid)
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def verify_audit(path=None) -> dict:
    with db(path) as connection:
        events = [dict(row) for row in connection.execute("SELECT * FROM audit ORDER BY seq")]
    previous = "GENESIS"
    for event in events:
        payload = "|".join(
            [
                str(event["case_id"] or ""),
                event["actor"],
                event["event"],
                event["detail"],
                event["created_at"],
                event["previous_hash"],
            ]
        )
        expected = hashlib.sha256(payload.encode()).hexdigest()
        if event["previous_hash"] != previous or event["event_hash"] != expected:
            return {"valid": False, "broken_at_sequence": event["seq"], "events_checked": event["seq"]}
        previous = event["event_hash"]
    return {"valid": True, "events_checked": len(events), "head_hash": previous}


def record_tool_call(case_id, system, attempt, outcome, path=None) -> None:
    with db(path) as connection:
        connection.execute(
            "INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",
            (case_id, system, attempt, outcome, now()),
        )


def record_evidence(case_id, kind, ref, declared, status, detail, path=None) -> None:
    with db(path) as connection:
        connection.execute(
            "INSERT INTO evidence_items(case_id,kind,ref,declared,status,detail,created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (case_id, kind, ref, int(declared), status, detail, now()),
        )


def evidence_for(case_id, path=None) -> list:
    with db(path) as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM evidence_items WHERE case_id=? ORDER BY id", (case_id,)
            )
        ]


def save_run(run_id, case_id, status, plan, context, trace, handoffs, summary, error=None, path=None) -> None:
    payload = json.dumps
    with db(path) as connection:
        connection.execute(
            "INSERT INTO agent_runs(id,case_id,status,plan,context,trace,handoffs,summary,error,started_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                case_id,
                status,
                payload(plan),
                payload(context),
                payload(trace),
                payload(handoffs),
                payload(summary),
                error,
                now(),
            ),
        )


def finish_run(run_id, status, trace, handoffs, summary, error=None, path=None) -> None:
    with db(path) as connection:
        connection.execute(
            "UPDATE agent_runs SET status=?,trace=?,handoffs=?,summary=?,error=?,completed_at=? WHERE id=?",
            (
                status,
                json.dumps(trace),
                json.dumps(handoffs),
                json.dumps(summary),
                error,
                now(),
                run_id,
            ),
        )


def run_row(run_id, path=None):
    with db(path) as connection:
        row = connection.execute("SELECT * FROM agent_runs WHERE id=?", (run_id,)).fetchone()
    return _decode_run(dict(row)) if row else None


def latest_run(case_id, path=None):
    with db(path) as connection:
        row = connection.execute(
            "SELECT * FROM agent_runs WHERE case_id=? ORDER BY started_at DESC, rowid DESC LIMIT 1",
            (case_id,),
        ).fetchone()
    return _decode_run(dict(row)) if row else None


def runs_for(case_id, path=None) -> list:
    with db(path) as connection:
        rows = connection.execute(
            "SELECT * FROM agent_runs WHERE case_id=? ORDER BY started_at DESC, rowid DESC",
            (case_id,),
        ).fetchall()
    return [_decode_run(dict(row)) for row in rows]


def _decode_run(row: dict) -> dict:
    if "id" in row and "run_id" not in row:
        row["run_id"] = row["id"]
    for field in ("plan", "context", "trace", "handoffs", "summary"):
        raw = row.get(field)
        try:
            row[field] = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            row[field] = raw
    return row


def save_memory(scope, vendor_id, case_id, lesson, tags=None, path=None) -> int:
    with db(path) as connection:
        cursor = connection.execute(
            "INSERT INTO memory(scope,vendor_id,case_id,lesson,tags,created_at) VALUES(?,?,?,?,?,?)",
            (scope, vendor_id, case_id, lesson, json.dumps(tags or []), now()),
        )
        return int(cursor.lastrowid)


def recall_memory(vendor_id, limit=5, path=None) -> list:
    with db(path) as connection:
        rows = connection.execute(
            "SELECT * FROM memory WHERE vendor_id=? ORDER BY id DESC LIMIT ?",
            (vendor_id, limit),
        ).fetchall()
    return [_decode_memory(dict(row)) for row in rows]


def list_memory(limit=50, vendor_id=None, path=None) -> list:
    query = "SELECT * FROM memory"
    params = []
    if vendor_id:
        query += " WHERE vendor_id=?"
        params.append(vendor_id)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with db(path) as connection:
        rows = connection.execute(query, params).fetchall()
    return [_decode_memory(dict(row)) for row in rows]


def _decode_memory(row: dict) -> dict:
    try:
        row["tags"] = json.loads(row.get("tags") or "[]")
    except ValueError:
        row["tags"] = []
    return row
