# PayGuard X
**Trust before transaction.**

A synthetic demonstration of an agent-assisted workflow for investigating vendor bank-detail change requests before a consequential payment operation.

## Demo
Open `payguard-x/index.html` locally in a browser, or deploy the `payguard-x/` directory with the GitHub Actions workflow in `.github/workflows/pages.yml`.

## Included
- Overview dashboard and investigation list
- Synthetic VMS and POS source records
- Explainable deterministic risk scoring
- Human approval/denial gate
- Mock action service
- Scenario A: successful approved flow
- Scenario B: POS timeout, one bounded retry, recovery
- Scenario C: human denial and unchanged payment state
- Browser-local audit log and JSON export
- Lightweight in-browser acceptance checks

## Important limitations
This is a frontend-only demo. Agent stages are simulated; VMS/POS are local mock data; action execution only changes browser-local demo state; audit events use browser storage. It is not connected to TrueForge, real vendor systems, identity providers, banks, or payment rails. It is not production-ready and must not be used for real financial decisions.

## Demonstration
1. Reset demo data.
2. Run scenarios A, B and C in Scenario Lab.
3. Inspect Investigations and Audit Trail.
4. Run the prototype checks.
