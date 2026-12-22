"""Regression tests for the PayGuard X root agent and hardened workflows.

All data is synthetic. No payment or external provider is contacted.
"""
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app import main

SECRET = "test-reviewer-secret-1234567890"


def _client():
    return TestClient(main.app, headers={"X-Reviewer-Secret": SECRET})


@pytest.fixture
def client():
    os.environ["PAYGUARD_REVIEWER_SECRET"] = SECRET
    fd, path = tempfile.mkstemp()
    os.close(fd)
    main.DB_PATH = path
    main.init_db()
    main.pos.fail.clear()
    main.pos.hard_fail.clear()
    main.vms.hard_fail.clear()
    yield _client()
    main.pos.fail.clear()
    main.pos.hard_fail.clear()
    main.vms.hard_fail.clear()


def new_case(c, key=None, **overrides):
    payload = {
        "vendor_id": "VND-1001", "request_id": "REQ-AGENT-001",
        "requester": "Finance reviewer", "requested_account": "ACCT-4812",
        "identity_verified": True, "document_verified": True,
    }
    payload.update(overrides)
    response = c.post("/cases", json=payload, headers={"Idempotency-Key": key or f"k-{payload['request_id']}"})
    assert response.status_code == 201, response.text
    return response.json()


def test_intake_creates_persisted_case_with_full_schema(client):
    case = new_case(client)
    assert case["status"] == "RECEIVED"
    assert case["decision"] == "PENDING"
    assert case["action_state"] == "UNCHANGED"
    assert case["risk_score"] is None
    assert case["vendor_id"] == "VND-1001"
    events = client.get("/audit").json()
    assert any(e["event"] == "CASE_CREATED" and e["case_id"] == case["id"] for e in events)


def test_intake_is_idempotent(client):
    first = new_case(client, key="idem-fixed")
    replay = new_case(client, key="idem-fixed")
    assert replay["id"] == first["id"]
    cases = client.get("/cases").json()
    assert len(cases) == 1


def test_intake_requires_idempotency_key(client):
    response = client.post("/cases", json={
        "vendor_id": "VND-1001", "request_id": "REQ-NOKEY",
        "requester": "Finance reviewer", "requested_account": "ACCT-4812",
    })
    assert response.status_code == 400


def test_root_agent_runs_subagents_and_tools(client):
    case = new_case(client)
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["run_status"] == "COMPLETED"
    assert result["case"]["status"] == "AWAITING_APPROVAL"
    assert result["case"]["decision"] == "PENDING"
    assert result["risk"]["level"] == "LOW"
    assert result["policy"]["eligible_for_approval"] is True
    assert result["policy"]["proposal"]["requires_human_approval"] is True
    # Specialized sub-agents actually executed in order
    agents_run = [h["to"] for h in result["handoffs"]]
    assert agents_run == [
        "intake_agent", "evidence_agent", "source_recon_agent",
        "risk_agent", "policy_agent", "report_agent",
    ]
    assert all(h["status"] in ("completed", "ok") for h in result["handoffs"])
    assert len(result["plan"]) == 6
    assert len(result["trace"]) >= 6
    # Real tool calls recorded for both independent synthetic systems
    calls = client.get(f"/cases/{case['id']}/tools").json()
    assert {c["system"] for c in calls} == {"VMS", "POS"}
    assert all(c["outcome"] == "SUCCESS" for c in calls)
    # Evidence persisted
    evidence = client.get(f"/cases/{case['id']}/evidence").json()
    assert {e["kind"] for e in evidence} == {"identity", "document"}
    assert all(e["status"] == "ATTESTED" for e in evidence)
    # Action not yet performed
    assert result["case"]["action_state"] == "UNCHANGED"
    assert result["report"]["synthetic"] is True
    assert result["report"]["approval"]["required"] is True
    # Trace persisted and readable
    trace = client.get(f"/cases/{case['id']}/trace").json()
    assert trace["run_id"] == result["run_id"]
    assert len(trace["handoffs"]) == 6
    assert trace["summary"]["case_status"] == "AWAITING_APPROVAL"
    assert trace["context"]["compacted"] is False
    assert trace["context"]["estimated_chars"] <= trace["context"]["budget_chars"]


def test_invalid_evidence_reference_blocks_case(client):
    case = new_case(client, identity_ref="IDV-9999-ABCD")  # bound to different vendor
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    assert result["policy"]["eligible_for_approval"] is False
    assert any(b["code"] == "EVIDENCE_IDENTITY_INVALID" for b in result["policy"]["blockers"])
    identity = next(e for e in result["evidence"] if e["kind"] == "identity")
    assert identity["status"] == "INVALID"


def test_contradictory_evidence_blocks_case(client):
    case = new_case(client, identity_verified=False, identity_ref="IDV-1001-AB12")
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    identity = next(e for e in result["evidence"] if e["kind"] == "identity")
    assert identity["status"] == "CONTRADICTION"


def test_missing_evidence_blocks_case(client):
    case = new_case(client, identity_verified=False, document_verified=False)
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    assert result["risk"]["level"] == "MEDIUM"
    codes = {b["code"] for b in result["policy"]["blockers"]}
    assert "EVIDENCE_IDENTITY_MISSING" in codes and "EVIDENCE_DOCUMENT_MISSING" in codes


def test_evidence_reference_reuse_across_cases_is_contradiction(client):
    first = new_case(client, request_id="REQ-REF-1", identity_ref="IDV-1001-AB12")
    assert client.post(f"/cases/{first['id']}/investigate").json()["case"]["status"] == "AWAITING_APPROVAL"
    second = new_case(client, request_id="REQ-REF-2", identity_ref="IDV-1001-AB12")
    result = client.post(f"/cases/{second['id']}/investigate").json()
    identity = next(e for e in result["evidence"] if e["kind"] == "identity")
    assert identity["status"] == "CONTRADICTION"
    assert result["case"]["status"] == "SAFE_HOLD"


def test_transient_pos_timeout_recovers_with_bounded_retry(client):
    case = new_case(client)
    result = client.post(f"/cases/{case['id']}/investigate?simulate_pos_timeout=true").json()
    assert result["recovered"] is True
    assert result["retries"] == 1
    assert result["case"]["status"] == "AWAITING_APPROVAL"
    calls = client.get(f"/cases/{case['id']}/tools").json()
    pos_calls = [c for c in calls if c["system"] == "POS"]
    assert [c["attempt"] for c in pos_calls] == [1, 2]
    assert [c["outcome"] for c in pos_calls] == ["TIMEOUT", "SUCCESS"]


def test_unrecovered_pos_failure_safe_holds_and_can_recover_later(client):
    case = new_case(client)
    main.pos.hard_fail.add(case["vendor_id"])
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    assert result["run_status"] == "SAFE_HOLD"
    assert result["tool_errors"][0]["code"] == "POS_TIMEOUT_UNRECOVERED"
    assert any(b["code"] == "POS_TIMEOUT_UNRECOVERED" for b in result["policy"]["blockers"])
    # Approval is impossible while in safe hold
    assert client.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP", "reason": "Try approve"}).status_code == 409
    # Recover: clear the injected outage and re-run the root agent
    main.pos.hard_fail.clear()
    recovered = client.post(f"/cases/{case['id']}/investigate").json()
    assert recovered["case"]["status"] == "AWAITING_APPROVAL"
    assert recovered["policy"]["eligible_for_approval"] is True
    runs = client.get(f"/cases/{case['id']}/trace?all_runs=true").json()["runs"]
    assert len(runs) == 2
    assert {r["status"] for r in runs} == {"SAFE_HOLD", "COMPLETED"}
    # Audit chain remains valid across the failure and recovery
    assert client.get("/audit/verify").json()["valid"] is True


def test_vms_failure_safe_holds(client):
    case = new_case(client)
    main.vms.hard_fail.add(case["vendor_id"])
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    assert result["tool_errors"][0]["system"] == "VMS"


def test_account_mismatch_safe_holds(client):
    case = new_case(client, requested_account="ACCT-9999")
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    assert result["risk"]["level"] == "HIGH"
    codes = {b["code"] for b in result["policy"]["blockers"]}
    assert {"VMS_REQUESTED_MISMATCH", "POS_REQUESTED_MISMATCH"} <= codes


def test_unknown_vendor_safe_holds(client):
    case = new_case(client, vendor_id="VND-0000")
    result = client.post(f"/cases/{case['id']}/investigate").json()
    assert result["case"]["status"] == "SAFE_HOLD"
    assert any(b["code"] == "VENDOR_UNKNOWN" for b in result["policy"]["blockers"])


def test_persistent_memory_written_and_recalled_on_next_case(client):
    first = new_case(client, request_id="REQ-MEM-1")
    client.post(f"/cases/{first['id']}/investigate")
    memory = client.get("/memory").json()["lessons"]
    assert memory and memory[0]["vendor_id"] == "VND-1001"
    assert "VND-1001: status=AWAITING_APPROVAL" in memory[0]["lesson"]
    # A fresh DB init (same file) still has the lesson, and it is recalled on the next run
    main.init_db()
    second = new_case(client, request_id="REQ-MEM-2")
    result = client.post(f"/cases/{second['id']}/investigate").json()
    assert any("VND-1001" in hint for hint in result["memory_hints_used"])
    trace = client.get(f"/cases/{second['id']}/trace").json()
    assert trace["context"]["memory_hint_count"] >= 1
    audit = client.get(f"/audit?x=1").json()
    assert any(e["event"] == "MEMORY_RETRIEVED" and e["case_id"] == second["id"] for e in audit)


def test_context_engineering_compacts_long_history(client):
    case = new_case(client)
    # Generate a long audit history for this case
    for i in range(60):
        main.audit(case["id"], "TEST_HARNESS", "TEST_NOISE", f"event {i} " + "x" * 80)
    result = client.post(f"/cases/{case['id']}/investigate").json()
    trace = client.get(f"/cases/{case['id']}/trace").json()
    context = trace["context"]
    assert context["audit_summary"]["total_events"] >= 60
    assert context["compacted"] is True
    assert context["estimated_chars"] <= context["budget_chars"]
    assert context["audit_summary"]["compacted"] is True
    assert result["case"]["status"] == "AWAITING_APPROVAL"  # compaction never drops safety facts
    events = client.get("/audit").json()
    assert any(e["event"] == "CONTEXT_BUILT" and '"compacted": true' in e["detail"] for e in events if e["case_id"] == case["id"])


def test_approval_flow_single_use_and_audited(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    token = client.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP Lead", "reason": "Reviewed synthetic evidence"}).json()
    assert token["single_use"] is True and token["case_id"] == case["id"]
    decided = client.post(f"/cases/{case['id']}/decision", json={
        "reviewer": "Human AP Lead", "reason": "Reviewed synthetic evidence", "approval_id": token["approval_id"],
    })
    assert decided.status_code == 200
    body = decided.json()
    assert body["decision"] == "APPROVED"
    assert body["status"] == "COMPLETED"
    assert body["action_state"] == "MOCK_CHANGE_APPLIED"
    # Replay must fail and must not change the stored decision
    replay = client.post(f"/cases/{case['id']}/decision", json={
        "reviewer": "Human AP Lead", "reason": "Replay attempt", "approval_id": token["approval_id"],
    })
    assert replay.status_code == 409
    assert client.get(f"/cases/{case['id']}").json()["action_state"] == "MOCK_CHANGE_APPLIED"
    events = [e["event"] for e in client.get("/audit").json() if e["case_id"] == case["id"]]
    assert events.count("HUMAN_APPROVED") == 1
    assert events.count("EXECUTED") == 1
    assert client.get("/audit/verify").json()["valid"] is True
    report = client.get(f"/cases/{case['id']}/report").json()
    assert report["decision"] == "APPROVED"
    assert report["recommendation"] == "APPROVED_MOCK_ACTION"


def test_approval_token_bound_to_reviewer_and_case(client):
    first = new_case(client, request_id="REQ-BIND-1")
    second = new_case(client, request_id="REQ-BIND-2")
    client.post(f"/cases/{first['id']}/investigate")
    client.post(f"/cases/{second['id']}/investigate")
    token = client.post(f"/cases/{first['id']}/approval", json={"reviewer": "Human AP Lead", "reason": "Reviewed evidence"}).json()
    wrong_reviewer = client.post(f"/cases/{first['id']}/decision", json={
        "reviewer": "Another Person", "reason": "Reviewed evidence", "approval_id": token["approval_id"],
    })
    assert wrong_reviewer.status_code == 403
    wrong_case = client.post(f"/cases/{second['id']}/decision", json={
        "reviewer": "Human AP Lead", "reason": "Reviewed evidence", "approval_id": token["approval_id"],
    })
    assert wrong_case.status_code == 403
    # Token is still unused and usable by the right reviewer on the right case
    ok = client.post(f"/cases/{first['id']}/decision", json={
        "reviewer": "Human AP Lead", "reason": "Reviewed evidence", "approval_id": token["approval_id"],
    })
    assert ok.status_code == 200
    assert client.get(f"/cases/{second['id']}").json()["action_state"] == "UNCHANGED"


def test_decision_requires_approval_reference(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    response = client.post(f"/cases/{case['id']}/decision", json={"reviewer": "Human AP", "reason": "No token here"})
    assert response.status_code == 403
    assert client.get(f"/cases/{case['id']}").json()["action_state"] == "UNCHANGED"


def test_approval_requires_reviewer_secret(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    anonymous = TestClient(main.app)
    assert anonymous.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP", "reason": "No secret given"}).status_code == 403
    assert anonymous.post(f"/cases/{case['id']}/decision", json={"reviewer": "Human AP", "reason": "No secret given"}).status_code == 403
    wrong = anonymous.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP", "reason": "No secret given"}, headers={"X-Reviewer-Secret": "x" * 30})
    assert wrong.status_code == 403


def test_approval_disabled_without_configured_secret(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    os.environ["PAYGUARD_REVIEWER_SECRET"] = ""
    try:
        response = client.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP", "reason": "Attempt approval"})
        assert response.status_code == 503
    finally:
        os.environ["PAYGUARD_REVIEWER_SECRET"] = SECRET


def test_denial_blocks_action_and_cannot_be_redecided(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    denied = client.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP", "reason": "DENY: evidence not convincing"})
    assert denied.status_code == 200 and denied.json()["decision"] == "DENIED"
    stored = client.get(f"/cases/{case['id']}").json()
    assert stored["status"] == "BLOCKED" and stored["action_state"] == "UNCHANGED"
    again = client.post(f"/cases/{case['id']}/decision", json={"reviewer": "Human AP", "reason": "Try approve now"})
    assert again.status_code == 409
    events = [e["event"] for e in client.get("/audit").json() if e["case_id"] == case["id"]]
    assert "HUMAN_DENIED" in events and "NOT_EXECUTED" in events and "EXECUTED" not in events
    assert client.get("/audit/verify").json()["valid"] is True


def test_denial_via_decision_endpoint(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    response = client.post(f"/cases/{case['id']}/decision", json={"reviewer": "Human AP", "reason": "DENY: suspected fraud"})
    assert response.status_code == 200
    assert response.json()["decision"] == "DENIED"
    assert response.json()["action_state"] == "UNCHANGED"


def test_source_drift_before_action_safe_holds(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    token = client.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP Lead", "reason": "Reviewed evidence"}).json()
    # Simulate the source record changing after approval was prepared
    original_vms = main.vms.ROOT if hasattr(main.vms, "ROOT") else None
    main.vms.records["VND-1001"] = "ACCT-7777"
    try:
        drifted = client.post(f"/cases/{case['id']}/decision", json={
            "reviewer": "Human AP Lead", "reason": "Reviewed evidence", "approval_id": token["approval_id"],
        })
        assert drifted.status_code == 409
        stored = client.get(f"/cases/{case['id']}").json()
        assert stored["status"] == "SAFE_HOLD"
        assert stored["action_state"] == "UNCHANGED"
        events = [e["event"] for e in client.get("/audit").json() if e["case_id"] == case["id"]]
        assert "PRE_ACTION_CHECK_FAILED" in events and "ACTION_BLOCKED" in events
        assert client.get("/audit/verify").json()["valid"] is True
    finally:
        main.vms.records["VND-1001"] = "ACCT-4812"
    assert original_vms is None or original_vms == main.vms.records


def test_tool_failure_during_pre_approval_check_safe_holds(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    main.pos.hard_fail.add(case["vendor_id"])
    response = client.post(f"/cases/{case['id']}/approval", json={"reviewer": "Human AP Lead", "reason": "Reviewed evidence"})
    assert response.status_code == 409
    stored = client.get(f"/cases/{case['id']}").json()
    assert stored["status"] == "SAFE_HOLD" and stored["action_state"] == "UNCHANGED"


def test_reinvestigation_blocked_once_awaiting_or_decided(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    assert client.post(f"/cases/{case['id']}/investigate").status_code == 409


def test_agents_roster_and_report_traceability(client):
    roster = client.get("/agents").json()
    names = {a["name"] for a in roster["agents"]}
    assert {"root_coordinator", "intake_agent", "evidence_agent", "source_recon_agent", "risk_agent", "policy_agent", "report_agent"} <= names
    assert roster["policy"]["synthetic_only"] is True
    assert any(t["name"] == "vms.read_vendor_bank_record" for t in roster["tools"])
    case = new_case(client)
    run = client.post(f"/cases/{case['id']}/investigate").json()
    report = client.get(f"/cases/{case['id']}/report").json()
    assert report["agent_run"]["run_id"] == run["run_id"]
    assert report["agent_run"]["summary"]["case_status"] == "AWAITING_APPROVAL"
    assert len(report["audit_events"]) == report["audit_event_count"]
    assert report["audit_event_count"] >= 10
    assert report["memory_lessons"]
    assert report["synthetic"] is True


def test_dashboard_and_bridge_served(client):
    assert client.get("/").status_code == 200
    assert "PayGuard X" in client.get("/").text or "payguard" in client.get("/").text.lower()
    bridge = client.get("/backend-bridge.js")
    assert bridge.status_code == 200
    assert "pgxBackendPanel" in bridge.text
    assert "payguatrd-x.onrender.com" not in bridge.text
    assert client.get("/backend/app/main.py").status_code == 404


def test_audit_chain_detects_tampering(client):
    case = new_case(client)
    client.post(f"/cases/{case['id']}/investigate")
    assert client.get("/audit/verify").json()["valid"] is True
    with main.store.db() as connection:
        connection.execute("UPDATE audit SET detail='tampered' WHERE seq=(SELECT MAX(seq) FROM audit)")
    result = client.get("/audit/verify").json()
    assert result["valid"] is False
    assert result["broken_at_sequence"] is not None


def test_health_reports_configuration_without_leaking_secret(client):
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["reviewer_auth_configured"] is True
    assert SECRET not in str(health)
