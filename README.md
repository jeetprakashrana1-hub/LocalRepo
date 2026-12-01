# PayGuard X
**Trust before transaction.**

A synthetic demonstration of an agent-assisted workflow for investigating vendor bank-detail change requests before a consequential payment operation.

## Repository contents
- Frontend dashboard and scenario lab in payguard-x/
- FastAPI backend and SQLite persistence in payguard-x/backend/
- Independent synthetic VMS and POS read interfaces
- Bounded POS timeout recovery (one retry)
- Evidence and source-reconciliation safe-hold rules
- Human approval/denial endpoint and mock-only action state
- Idempotency keys and hash-linked audit events
- Seven backend workflow tests and GitHub Actions CI

## Run the backend locally
From payguard-x/backend:
1. Install requirements.txt with pip.
2. Run uvicorn app.main:app --reload.
3. Open /docs on localhost:8000.

## Important limitations
The backend is a deterministic synthetic workflow service, not a connected TrueForge multi-agent deployment. The browser dashboard has not yet been wired to the backend. VMS/POS are mock services; no real vendor, identity, bank or payment systems are connected. The audit hash chain is tamper-evident, not immutable against privileged database access. This is not production-ready and must not be used for real financial decisions.

## Competition work still required
- Configure and demonstrate the actual TrueForge agent and mandatory approval gate.
- Connect the frontend to the API.
- Verify deployment and provide a working demo URL.
- Complete the official-template pitch deck, one-page Agent Card, final report and <=3-minute demonstration video.
