"""PayGuard X MCP server for the TrueForge agent.

Run separately from the FastAPI API: python -m app.mcp_server
All records/actions are synthetic. The only mutating action tool is explicitly
approval-gated (apply_mock_vendor_change) and requires a one-time approval token
issued through the secret-authenticated human approval endpoint.
"""
import os

import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = os.getenv("PAYGUARD_API_URL", "http://127.0.0.1:8000").rstrip("/")
REVIEWER_SECRET = os.getenv("PAYGUARD_REVIEWER_SECRET", "")
mcp = FastMCP("payguard-x")


def request(method: str, path: str, **kwargs):
    with httpx.Client(base_url=API_BASE, timeout=20.0) as client:
        response = client.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()


def _require_reviewer_secret():
    if len(REVIEWER_SECRET) < 24:
        raise RuntimeError("PAYGUARD_REVIEWER_SECRET is not configured; refusing human approval action")


@mcp.tool()
def create_case(vendor_id: str, request_id: str, requester: str,
                requested_account: str, identity_verified: bool = False,
                document_verified: bool = False, idempotency_key: str = "",
                identity_ref: str = "", document_ref: str = "") -> dict:
    """Create a synthetic vendor bank-detail change case. This does not change payment data."""
    key = idempotency_key.strip() or f"tf-{request_id}"
    payload = {
        "vendor_id": vendor_id, "request_id": request_id, "requester": requester,
        "requested_account": requested_account, "identity_verified": identity_verified,
        "document_verified": document_verified,
    }
    if identity_ref.strip():
        payload["identity_ref"] = identity_ref.strip()
    if document_ref.strip():
        payload["document_ref"] = document_ref.strip()
    return request("POST", "/cases", headers={"Idempotency-Key": key}, json=payload)


@mcp.tool()
def get_case(case_id: str) -> dict:
    """Read a PayGuard case and its current approval/action state."""
    return request("GET", f"/cases/{case_id}")


@mcp.tool()
def list_cases() -> list:
    """List all persisted synthetic cases."""
    return request("GET", "/cases")


@mcp.tool()
def investigate_case(case_id: str, simulate_pos_timeout: bool = False) -> dict:
    """Run the root agent on a case: independent synthetic VMS/POS tool calls with bounded retry,
    evidence validation, source reconciliation, deterministic risk, policy and memory."""
    return request("POST", f"/cases/{case_id}/investigate",
                   params={"simulate_pos_timeout": simulate_pos_timeout})


@mcp.tool()
def get_case_report(case_id: str) -> dict:
    """Read the traceable case report (evidence findings, source records, decision, agent run, audit count)."""
    return request("GET", f"/cases/{case_id}/report")


@mcp.tool()
def get_case_trace(case_id: str, all_runs: bool = False) -> dict:
    """Read the root agent trace: plan, sub-agent handoffs, tool calls, memory used, context policy."""
    params = {"all_runs": True} if all_runs else None
    return request("GET", f"/cases/{case_id}/trace", params=params)


@mcp.tool()
def get_case_evidence(case_id: str) -> list:
    """Read persisted evidence validation findings for a case."""
    return request("GET", f"/cases/{case_id}/evidence")


@mcp.tool()
def get_tool_history(case_id: str) -> list:
    """Read the persisted VMS/POS tool call history (attempts, latency, errors) for a case."""
    return request("GET", f"/cases/{case_id}/tools")


@mcp.tool()
def get_audit_events(case_id: str = "") -> list:
    """Read the audit trail. When case_id is supplied, return only that case's events."""
    events = request("GET", "/audit")
    return [event for event in events if not case_id or event.get("case_id") == case_id]


@mcp.tool()
def verify_audit_chain() -> dict:
    """Verify the hash-linked audit chain integrity."""
    return request("GET", "/audit/verify")


@mcp.tool()
def get_agents() -> dict:
    """List the root agent, specialized sub-agents, tool catalog and policy thresholds."""
    return request("GET", "/agents")


@mcp.tool()
def get_memory(vendor_id: str = "", limit: int = 20) -> dict:
    """Read persistent operational memory lessons (optionally filtered by vendor)."""
    params = {"limit": limit}
    if vendor_id.strip():
        params["vendor_id"] = vendor_id.strip()
    return request("GET", "/memory", params=params)


@mcp.tool()
def prepare_human_approval(case_id: str, reason: str) -> dict:
    """Issue a one-time case-bound approval reference for a human reviewer after reviewing the case report.
    The returned reference must be entered by the human into the pending approval prompt."""
    _require_reviewer_secret()
    if len(reason.strip()) < 5:
        raise ValueError("A review reason of at least 5 characters is required")
    return request("POST", f"/cases/{case_id}/approval",
                   headers={"X-Reviewer-Secret": REVIEWER_SECRET},
                   json={"reviewer": "TrueForge human approval", "reason": reason.strip()})


@mcp.tool()
def deny_case(case_id: str, reason: str) -> dict:
    """Record a human denial for a case. No mock action is executed."""
    _require_reviewer_secret()
    if len(reason.strip()) < 5:
        raise ValueError("A denial reason of at least 5 characters is required")
    return request("POST", f"/cases/{case_id}/approval",
                   headers={"X-Reviewer-Secret": REVIEWER_SECRET},
                   json={"reviewer": "TrueForge human approval", "reason": "DENY: " + reason.strip()})


@mcp.tool()
def apply_mock_vendor_change(case_id: str, reason: str, approval_id: str) -> dict:
    """Apply ONLY the synthetic mock change after explicit human approval with a one-time reference.
    The audit actor is a fixed label; do not accept a model-invented reviewer identity.
    Never use for real vendor, bank, or payment systems.
    """
    if not reason.strip() or not approval_id.strip():
        raise ValueError("A reason and one-time human approval reference are required")
    _require_reviewer_secret()
    return request("POST", f"/cases/{case_id}/decision",
                   headers={"X-Reviewer-Secret": REVIEWER_SECRET},
                   json={"reviewer": "TrueForge human approval", "reason": reason, "approval_id": approval_id})


if __name__ == "__main__":
    mcp.settings.host = os.getenv("MCP_HOST", "127.0.0.1")
    mcp.settings.port = int(os.getenv("MCP_PORT", "8001"))
    mcp.run(transport="streamable-http")
