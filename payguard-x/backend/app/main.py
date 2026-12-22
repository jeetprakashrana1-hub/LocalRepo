"""PayGuard X FastAPI backend — synthetic demonstration only.

Repairs and extends the original API:
- fixed case creation INSERT (column/parameter mismatch previously broke intake)
- atomic idempotent intake and single-use approval consumption
- source-drift and tool-error handling during approval/decision (safe hold, not 500)
- root agent pipeline wired into /investigate with trace, handoffs, evidence, memory
- same-origin dashboard routes so the frontend and API run in one deployment
"""
import hmac
import os
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import agent, store
from .tools import POS, VMS, VENDOR_DIRECTORY

DB_PATH = os.getenv(
    "PAYGUARD_DB", str(Path(__file__).resolve().parents[1] / "payguard.sqlite3")
)
store.DB_PATH = DB_PATH
FRONTEND_DIR = Path(__file__).resolve().parents[2]

app = FastAPI(title="PayGuard X API", version="0.4.0")

_origins = os.getenv("PAYGUARD_CORS_ORIGINS", "*").strip()
# Local synthetic demo: default allows any origin; set PAYGUARD_CORS_ORIGINS to restrict.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _origins == "*" else [o.strip() for o in _origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def now():
    return store.now()


def db():
    store.DB_PATH = DB_PATH
    return store.db(DB_PATH)


def init_db():
    store.DB_PATH = DB_PATH
    store.init_db(DB_PATH)


init_db()
vms = VMS()
pos = POS()


def audit(cid, actor, event, detail):
    store.DB_PATH = DB_PATH
    return store.audit(cid, actor, event, detail, DB_PATH)


def require_reviewer_secret(secret: Optional[str]):
    expected = os.getenv("PAYGUARD_REVIEWER_SECRET", "")
    if len(expected) < 24:
        raise HTTPException(503, "Reviewer secret is not configured; approval is disabled")
    if not secret or not hmac.compare_digest(secret, expected):
        raise HTTPException(403, "Reviewer authentication failed")


def require_human_reviewer(reviewer: str) -> str:
    cleaned = (reviewer or "").strip()
    if len(cleaned) < 2 or cleaned.lower().startswith("system"):
        raise HTTPException(422, "Human reviewer required")
    return cleaned


def get_case(cid):
    with db() as connection:
        row = connection.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone()
    if not row:
        raise HTTPException(404, "Case not found")
    return dict(row)


def _source_drift(c):
    """Compare current source records against the persisted investigation state."""
    try:
        va = vms.read(c["vendor_id"])
        pa = pos.read(c["vendor_id"], c["id"])
    except Exception as error:  # Tool outages are a safe-hold condition, not a 500
        return f"Source read failed during re-check: {error}"
    if va != pa:
        return "VMS and POS records changed and no longer agree"
    if c["vms_account"] is not None and va != c["vms_account"]:
        return "VMS account changed since investigation"
    if c["pos_account"] is not None and pa != c["pos_account"]:
        return "POS account changed since investigation"
    if pa != c["requested_account"]:
        return "Source records no longer match the requested account"
    return None


def _hold_for_drift(c, event, message):
    with db() as connection:
        connection.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?", (now(), c["id"]))
    audit(c["id"], "POLICY_ENGINE", event, message)
    audit(c["id"], "POLICY_ENGINE", "ACTION_BLOCKED", "Source drift or tool failure detected before consequential action")
    raise HTTPException(409, "Source changed; safe hold")


class Intake(BaseModel):
    vendor_id: str = Field(min_length=3, max_length=32)
    request_id: str = Field(min_length=3, max_length=64)
    requester: str = Field(min_length=2, max_length=128)
    requested_account: str = Field(min_length=4, max_length=32)
    identity_verified: bool = False
    document_verified: bool = False
    identity_ref: Optional[str] = Field(default=None, max_length=64)
    document_ref: Optional[str] = Field(default=None, max_length=64)


class Review(BaseModel):
    reviewer: str = Field(min_length=2, max_length=128)
    reason: str = Field(min_length=5, max_length=1000)
    approval_id: Optional[str] = Field(default=None, max_length=128)


@app.get("/health")
def health():
    configured = len(os.getenv("PAYGUARD_REVIEWER_SECRET", "")) >= 24
    return {
        "status": "ok",
        "mode": "synthetic-demo",
        "version": app.version,
        "agents": len(agent.AGENT_REGISTRY),
        "root_agent": "deterministic-root-agent",
        "reviewer_auth_configured": configured,
        "synthetic_systems": ["VMS", "POS"],
    }


@app.post("/cases", status_code=201)
def create(x: Intake, idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key")):
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(400, "Idempotency-Key required")
    key = idempotency_key.strip()
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        old = connection.execute("SELECT id FROM cases WHERE idempotency_key=?", (key,)).fetchone()
        if old:
            connection.execute("COMMIT")
            return get_case(old["id"])
        cid = store.new_id("PGX")
        ts = now()
        connection.execute(
            "INSERT INTO cases(id,vendor_id,request_id,requester,requested_account,status,risk_score,risk_level,"
            "identity_ok,document_ok,vms_account,pos_account,action_state,decision,created_at,updated_at,"
            "idempotency_key,identity_ref,document_ref) "
            "VALUES(?,?,?,?,?,'RECEIVED',NULL,NULL,?,?,NULL,NULL,'UNCHANGED','PENDING',?,?,?,?,?)",
            (
                cid, x.vendor_id.strip(), x.request_id.strip(), x.requester.strip(),
                x.requested_account.strip().upper(), int(x.identity_verified), int(x.document_verified),
                ts, ts, key, (x.identity_ref or "").strip() or None, (x.document_ref or "").strip() or None,
            ),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    audit(cid, "API", "CASE_CREATED", "Synthetic request")
    return get_case(cid)


def _investigate(cid: str, simulate_pos_timeout: bool = False):
    x = get_case(cid)
    if x["status"] not in ("RECEIVED", "SAFE_HOLD") or x["decision"] != "PENDING":
        raise HTTPException(409, "Case not eligible")
    if x["status"] == "SAFE_HOLD":
        audit(cid, "ROOT_AGENT", "REINVESTIGATION_REQUESTED", "Recovery attempt on safe-held case")
    return agent.run_investigation(cid, vms, pos, simulate_pos_timeout=simulate_pos_timeout)


@app.post("/cases/{cid}/investigate")
def investigate(cid: str, simulate_pos_timeout: bool = False):
    """Run the root agent investigation pipeline on the case."""
    return _investigate(cid, simulate_pos_timeout)


@app.post("/cases/{cid}/agent/run")
def agent_run(cid: str, simulate_pos_timeout: bool = False):
    """Explicit alias for the root agent run pipeline."""
    return _investigate(cid, simulate_pos_timeout)


def _deny_case(cid: str, reviewer: str, reason: str):
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT status,decision FROM cases WHERE id=?", (cid,)).fetchone()
        if not row or row["status"] != "AWAITING_APPROVAL" or row["decision"] != "PENDING":
            connection.execute("ROLLBACK")
            raise HTTPException(409, "Case is not eligible for human denial")
        connection.execute(
            "UPDATE cases SET decision='DENIED',status='BLOCKED',action_state='UNCHANGED',updated_at=? WHERE id=?",
            (now(), cid),
        )
        connection.execute("COMMIT")
    except HTTPException:
        raise
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    audit(cid, reviewer, "HUMAN_DENIED", reason)
    audit(cid, "MOCK_ACTION", "NOT_EXECUTED", "Denied; state unchanged")
    return get_case(cid)


@app.post("/cases/{cid}/approval")
def issue_human_approval(
    cid: str, x: Review, reviewer_secret: Optional[str] = Header(None, alias="X-Reviewer-Secret")
):
    require_reviewer_secret(reviewer_secret)
    c = get_case(cid)
    if c["status"] != "AWAITING_APPROVAL" or c["decision"] != "PENDING":
        raise HTTPException(409, "Case is not eligible for approval")
    reviewer = require_human_reviewer(x.reviewer)
    if x.reason.strip().lower().startswith("deny:"):
        _deny_case(cid, reviewer, x.reason.strip())
        return {"decision": "DENIED", "action_state": "UNCHANGED"}
    drift = _source_drift(c)
    if drift:
        _hold_for_drift(c, "PRE_APPROVAL_CHECK_FAILED", drift)
    approval_id = uuid.uuid4().hex
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT status,decision FROM cases WHERE id=?", (cid,)).fetchone()
        if not row or row["status"] != "AWAITING_APPROVAL" or row["decision"] != "PENDING":
            connection.execute("ROLLBACK")
            raise HTTPException(409, "Case is not eligible for approval")
        connection.execute(
            "INSERT INTO approvals(id,case_id,reviewer,reason,used,created_at) VALUES(?,?,?,?,0,?)",
            (approval_id, cid, reviewer, x.reason.strip(), now()),
        )
        connection.execute("COMMIT")
    except HTTPException:
        raise
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    audit(cid, reviewer, "HUMAN_APPROVAL_TOKEN_ISSUED", "One-time approval bound to this case and reviewer")
    return {
        "approval_id": approval_id,
        "case_id": cid,
        "reviewer": reviewer,
        "scope": "single synthetic mock action",
        "single_use": True,
    }


@app.post("/cases/{cid}/decision")
def decision(
    cid: str, x: Review, reviewer_secret: Optional[str] = Header(None, alias="X-Reviewer-Secret")
):
    require_reviewer_secret(reviewer_secret)
    c = get_case(cid)
    if c["status"] != "AWAITING_APPROVAL" or c["decision"] != "PENDING":
        raise HTTPException(409, "Not eligible for human approval")
    reviewer = require_human_reviewer(x.reviewer)
    if x.reason.strip().lower().startswith("deny:"):
        return _deny_case(cid, reviewer, x.reason.strip())
    if not x.approval_id:
        raise HTTPException(403, "A one-time human approval reference is required")
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        approval = connection.execute(
            "SELECT * FROM approvals WHERE id=? AND case_id=? AND reviewer=? AND used=0",
            (x.approval_id, cid, reviewer),
        ).fetchone()
        if not approval:
            connection.execute("ROLLBACK")
            raise HTTPException(403, "Approval reference invalid, mismatched, or already used")
        consumed = connection.execute(
            "UPDATE approvals SET used=1 WHERE id=? AND used=0", (x.approval_id,)
        ).rowcount
        if consumed != 1:
            connection.execute("ROLLBACK")
            raise HTTPException(403, "Approval reference invalid, mismatched, or already used")
        connection.execute("COMMIT")
    except HTTPException:
        raise
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()

    drift = _source_drift(c)
    if drift:
        _hold_for_drift(c, "PRE_ACTION_CHECK_FAILED", drift)

    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        updated = connection.execute(
            "UPDATE cases SET decision='APPROVED',status='COMPLETED',action_state='MOCK_CHANGE_APPLIED',updated_at=? "
            "WHERE id=? AND status='AWAITING_APPROVAL' AND decision='PENDING'",
            (now(), cid),
        ).rowcount
        if updated != 1:
            connection.execute("ROLLBACK")
            raise HTTPException(409, "Case state changed before the mock action could be recorded")
        connection.execute("COMMIT")
    except HTTPException:
        raise
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    audit(cid, reviewer, "HUMAN_APPROVED", x.reason.strip())
    audit(cid, "MOCK_ACTION", "EXECUTED", "Synthetic mock action only; one-time approval reference consumed")
    return get_case(cid)


@app.get("/cases")
def list_cases():
    with db() as connection:
        return [dict(r) for r in connection.execute("SELECT * FROM cases ORDER BY created_at DESC")]


@app.get("/cases/{cid}")
def read_case(cid: str):
    return get_case(cid)


@app.get("/cases/{cid}/tools")
def tool_history(cid: str):
    get_case(cid)
    with db() as connection:
        return [dict(r) for r in connection.execute("SELECT * FROM tool_calls WHERE case_id=? ORDER BY id", (cid,))]


@app.get("/cases/{cid}/evidence")
def evidence_history(cid: str):
    get_case(cid)
    store.DB_PATH = DB_PATH
    return store.evidence_for(cid, DB_PATH)


@app.get("/cases/{cid}/trace")
def case_trace(cid: str, all_runs: bool = Query(False)):
    get_case(cid)
    store.DB_PATH = DB_PATH
    if all_runs:
        return {"case_id": cid, "runs": store.runs_for(cid, DB_PATH)}
    run = store.latest_run(cid, DB_PATH)
    if not run:
        raise HTTPException(404, "No agent run recorded for this case")
    return run


@app.get("/audit")
def audit_history():
    with db() as connection:
        return [dict(r) for r in connection.execute("SELECT * FROM audit ORDER BY seq")]


@app.get("/audit/verify")
def verify_audit():
    store.DB_PATH = DB_PATH
    return store.verify_audit(DB_PATH)


@app.get("/agents")
def list_agents():
    return {
        "runtime": "deterministic-root-agent",
        "note": "Rule-based planner/executor with real tool calls, memory and audit; no external LLM provider is required.",
        "agents": agent.AGENT_REGISTRY,
        "tools": agent.TOOL_CATALOG,
        "policy": agent.POLICY,
        "vendors": VENDOR_DIRECTORY,
    }


@app.get("/memory")
def memory(limit: int = Query(50, ge=1, le=500), vendor_id: Optional[str] = None):
    store.DB_PATH = DB_PATH
    return {"lessons": store.list_memory(limit=limit, vendor_id=vendor_id, path=DB_PATH)}


@app.get("/cases/{cid}/report")
def case_report(cid: str):
    x = get_case(cid)
    with db() as connection:
        events = [
            dict(r)
            for r in connection.execute(
                "SELECT seq,actor,event,detail,created_at,event_hash FROM audit WHERE case_id=? ORDER BY seq", (cid,)
            )
        ]
    store.DB_PATH = DB_PATH
    run = store.latest_run(cid, DB_PATH)
    findings = store.evidence_for(cid, DB_PATH)
    lessons = store.recall_memory(x["vendor_id"], limit=5, path=DB_PATH)
    return {
        "case_id": x["id"], "vendor_id": x["vendor_id"], "request_id": x["request_id"],
        "status": x["status"], "risk_score": x["risk_score"], "risk_level": x["risk_level"],
        "evidence": {
            "identity_verified": bool(x["identity_ok"]),
            "document_verified": bool(x["document_ok"]),
            "findings": findings,
        },
        "source_records": {"vms_account": x["vms_account"], "pos_account": x["pos_account"]},
        "decision": x["decision"], "action_state": x["action_state"],
        "recommendation": "SAFE_HOLD" if x["status"] == "SAFE_HOLD" else (
            "APPROVED_MOCK_ACTION" if x["decision"] == "APPROVED"
            else "AWAITING_HUMAN_DECISION" if x["decision"] == "PENDING"
            else "DENIED"
        ),
        "audit_event_count": len(events), "audit_events": events,
        "agent_run": run,
        "memory_lessons": lessons,
        "synthetic": True,
        "limitations": [
            "Synthetic records only; no real bank, vendor, identity or payment systems are connected.",
            "Mock action only. Approval requires the configured reviewer secret.",
            "Audit chain is tamper-evident, not immutable against privileged database access.",
        ],
    }


# --- Same-origin dashboard routes (only explicitly allowed public assets) ---
_STATIC_FILES = {
    "/": "index.html",
    "/dashboard": "index.html",
    "/index.html": "index.html",
    "/backend-bridge.js": "backend-bridge.js",
    "/style.css": "style.css",
}


def _register_static_routes():
    for route, filename in _STATIC_FILES.items():
        if (FRONTEND_DIR / filename).exists():
            def make(path=filename):
                def endpoint():
                    return FileResponse(FRONTEND_DIR / path)
                return endpoint
            app.add_api_route(route, make(), methods=["GET"], include_in_schema=False)


_register_static_routes()
