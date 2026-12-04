# PayGuard X
**Trust before transaction.**

PayGuard X is a synthetic agent-assisted workflow for investigating vendor bank-detail change requests before a consequential payment operation.

## Current repository
- Frontend dashboard in `payguard-x/index.html` with a live FastAPI bridge in `payguard-x/backend-bridge.js`
- FastAPI + SQLite backend with idempotent case creation, independent synthetic VMS/POS lookups, bounded POS retry, safe-hold rules, human approval/denial, mock-only action, and hash-linked audit events
- Case report endpoint and audit-chain verification endpoint
- TrueForge MCP server, agent manifest, SDK provisioning script, and investigation skill under `payguard-x/trueforge/`
- Windows local launcher: `payguard-x/start-local.ps1`
- Seven existing backend workflow tests and GitHub Actions CI

## Run locally (Windows)
1. Download/clone this repository.
2. Open PowerShell in `payguard-x`.
3. Run `Set-ExecutionPolicy -Scope Process Bypass` if Windows blocks the local script, then `.\start-local.ps1`.
4. The dashboard opens at `http://127.0.0.1:8080`; the API docs at `http://127.0.0.1:8000/docs`; TrueForge at `http://localhost:8790`.
5. Configure a model provider in TrueForge. Follow `payguard-x/trueforge/README.md` to register the MCP connector named `payguard-x` and create the agent.

The dashboard's **Connected investigation workflow** panel calls the backend and persists cases in SQLite. The existing scenario laboratory is a separate browser-only demonstration; do not confuse its local traces with backend or TrueForge execution.

## TrueForge status
The repository now contains the integration code and a TrueForge agent specification. A local TrueForge server, model-provider credentials, MCP connector registration, and the first real approval/denial run must still be configured and verified on the user's machine. The agent manifest enables five capabilities: Tool Approval, dynamic sub-agents, Memory, Context Engineering, and MCP tools. Tool Approval is explicitly required for the `apply_mock_vendor_change` tool. Sandbox execution is not enabled in the starter manifest because no Daytona provider is assumed.

## Safety and limits
All data is synthetic. No real bank, vendor, identity, or payment APIs are connected. Mock actions only. The hash-linked audit chain is tamper-evident, not immutable against privileged database access. The API is unauthenticated and CORS is permissive for localhost development only; do not expose it to the public internet. Never commit API keys or real financial data.

## Submission work remaining
The actual TrueForge run and approval pause must be demonstrated; the final official-template PDF deck, one-page Agent Card, final report, and <=3-minute demo video must be generated and checked against the organizer's upload fields. Prototype tier requires the GitHub repository, pitch deck, Agent Card, and demo video.
