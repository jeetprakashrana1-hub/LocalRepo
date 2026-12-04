"""Optional TrueForge SDK bridge. No credentials or external tools are bundled."""
import os
from typing import Any

def status() -> dict[str, Any]:
    configured = bool(os.getenv("TRUEFORGE_BASE_URL") and os.getenv("TRUEFORGE_AGENT_NAME"))
    return {
        "configured": configured,
        "base_url_set": bool(os.getenv("TRUEFORGE_BASE_URL")),
        "agent_name_set": bool(os.getenv("TRUEFORGE_AGENT_NAME")),
        "sdk_available": _sdk_available(),
        "server_reachable": reachable,\n        "mode": "connected" if configured and _sdk_available() and reachable else ("configured_unverified" if configured else "not_configured"),
        "note": "Requires a running TrueForge server, configured model provider, and saved agent. Configure MCP tools and approval policies in TrueForge; this bridge never auto-approves tool calls."
    }

def _sdk_available() -> bool:
    try:
        import trueforge_sdk  # noqa: F401
        return True
    except ImportError:
        return False

def run_advisory_turn(prompt: str) -> dict[str, Any]:
    """Run a saved TrueForge agent turn and stop safely on approval/question pauses."""
    cfg = status()
    if not cfg["configured"]:
        raise RuntimeError("Set TRUEFORGE_BASE_URL and TRUEFORGE_AGENT_NAME after configuring TrueForge.")
    if not cfg["sdk_available"]:
        raise RuntimeError("Install the optional trueforge-sdk package.")
    from trueforge_sdk import TrueForge
    client = TrueForge(base_url=os.environ["TRUEFORGE_BASE_URL"],
                       timeout=600,
                       token=os.getenv("TRUEFORGE_TOKEN") or None)
    session = client.sessions.create(agent={"name": os.environ["TRUEFORGE_AGENT_NAME"]})
    events = []
    turn_id = None
    final_status = "unknown"
    final_output = None
    with client.sessions.create_turn_stream(
        session_id=session.data.id,
        input=[{"type": "user.message", "content": prompt}],
    ) as stream:
        for event in stream:
            events.append({"id": getattr(event, "id", None),
                           "type": getattr(event, "type", "unknown"),
                           "thread_id": getattr(event, "thread_id", None),
                           "title": getattr(event, "title", None)})
            if getattr(event, "type", None) == "turn.created":
                turn_id = getattr(event, "turn_id", None)
            if getattr(event, "type", None) == "turn.done":
                state = getattr(event, "state", None)
                final_status = getattr(state, "status", "unknown")
                output = getattr(state, "output", None)
                final_output = getattr(output, "content", None) if output else None
            if getattr(event, "type", None) in ("tool.approval_required", "tool.response_required", "mcp.auth_required"):
                final_status = "paused"
                break
    return {"session_id": session.data.id, "turn_id": turn_id,
            "status": final_status, "output": final_output, "events": events}
