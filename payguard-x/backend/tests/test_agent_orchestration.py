from app import main

def test_agent_orchestrator_creates_approval_gate():
    c = main.TestClient(main.app) if hasattr(main, "TestClient") else None
    if c is None:
        from fastapi.testclient import TestClient
        c = TestClient(main.app)
    fd, path = __import__("tempfile").mkstemp()
    __import__("os").close(fd)
    main.DB_PATH = path
    main.init_db()
    created = c.post("/cases", json={
        "vendor_id": "VND-1001", "request_id": "REQ-AGENT-1",
        "requester": "Finance reviewer", "requested_account": "ACCT-4812",
        "identity_verified": True, "document_verified": True
    }, headers={"Idempotency-Key": "agent-run-1"})
    assert created.status_code == 201
    cid = created.json()["id"]
    result = c.post(f"/agent/run/{cid}")
    assert result.status_code == 200
    assert result.json()["case"]["status"] == "AWAITING_APPROVAL"
    assert result.json()["human_approval_required"] is True
    assert result.json()["action_executed"] is False
    assert len(result.json()["orchestration"]["events"]) >= 7

def test_agent_pos_timeout_recovers_with_one_retry():
    from fastapi.testclient import TestClient
    import tempfile, os
    fd, path = tempfile.mkstemp()
    os.close(fd)
    main.DB_PATH = path
    main.init_db()
    main.pos.fail.clear()
    c = TestClient(main.app)
    created = c.post("/cases", json={
        "vendor_id": "VND-1001", "request_id": "REQ-AGENT-2",
        "requester": "Finance reviewer", "requested_account": "ACCT-4812",
        "identity_verified": True, "document_verified": True
    }, headers={"Idempotency-Key": "agent-run-2"})
    cid = created.json()["id"]
    result = c.post(f"/agent/run/{cid}?simulate_pos_timeout=true")
    assert result.status_code == 200
    assert result.json()["case"]["status"] == "AWAITING_APPROVAL"
    outcomes = [x["outcome"] for x in c.get(f"/cases/{cid}/tools").json() if x["system"] == "POS"]
    assert outcomes == ["TIMEOUT", "SUCCESS"]
