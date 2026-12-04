"""PayGuard X MCP server for the TrueForge agent.
Run separately from the FastAPI API: python -m app.mcp_server
All records/actions are synthetic. The only mutating tool is explicitly approval-gated
in the TrueForge agent manifest (apply_mock_vendor_change).
"""
import os
import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = os.getenv("PAYGUARD_API_URL", "http://127.0.0.1:8000").rstrip("/")
REVIEWER_SECRET = os.getenv("PAYGUARD_REVIEWER_SECRET", "")
mcp = FastMCP("payguard-x")

def request(method: str, path: str, **kwargs):
    with httpx.Client(base_url=API_BASE, timeout=12.0) as client:
        response = client.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()

@mcp.tool()
def create_case(vendor_id: str, request_id: str, requester: str,
                requested_account: str, identity_verified: bool = False,
                document_verified: bool = False, idempotency_key: str = "") -> dict:
    """Create a synthetic vendor bank-detail change case. This does not change payment data."""
    key = idempotency_key.strip() or f"tf-{request_id}"
    return request("POST", "/cases", headers={"Idempotency-Key": key}, json={
        "vendor_id": vendor_id, "request_id": request_id, "requester": requester,
        "requested_account": requested_account, "identity_verified": identity_verified,
        "document_verified": document_verified
    })

@mcp.tool()
def get_case(case_id: str) -> dict:
    """Read a PayGuard case and its current approval/action state."""
    return request("GET", f"/cases/{case_id}")

@mcp.tool()
def investigate_case(case_id: str, simulate_pos_timeout: bool = False) -> dict:
    """Run independent synthetic VMS/POS checks, bounded retry, evidence policy and deterministic risk."""
    return request("POST", f"/cases/{case_id}/investigate",
                   params={"simulate_pos_timeout": simulate_pos_timeout})

@mcp.tool()
def get_audit_events(case_id: str = "") -> list:
    """Read the audit trail. When case_id is supplied, return only that case's events."""
    events = request("GET", "/audit")
    return [event for event in events if not case_id or event.get("case_id") == case_id]

@mcp.tool()
def apply_mock_vendor_change(case_id: str, reason: str, approval_id: str) -> dict:
    """Apply ONLY the synthetic mock change after TrueForge has obtained explicit human tool approval.
    TrueForge must pause for a human Allow/Deny decision before this tool is allowed to execute.
    The audit actor is a fixed label; do not accept a model-invented reviewer identity.
    Never use for real vendor, bank, or payment systems.
    """
    if not reason.strip() or not approval_id.strip():
        raise ValueError("A reason and one-time human approval reference are required")
    if len(REVIEWER_SECRET) < 24:
        raise RuntimeError("PAYGUARD_REVIEWER_SECRET is not configured; refusing mock action")
    return request("POST", f"/cases/{case_id}/decision",
                   headers={"X-Reviewer-Secret": REVIEWER_SECRET},
                   json={"reviewer": "TrueForge human approval", "reason": reason, "approval_id": approval_id})

if __name__ == "__main__":
    mcp.settings.host = os.getenv("MCP_HOST", "127.0.0.1")
    mcp.settings.port = int(os.getenv("MCP_PORT", "8001"))
    mcp.run(transport="streamable-http")
