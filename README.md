# PayGuard X
**Trust before transaction.**

PayGuard X is a synthetic agent-assisted workflow for investigating vendor bank-detail change requests before a consequential payment operation.

## Current repository
- Frontend dashboard in `payguard-x/index.html` with a live FastAPI bridge in `payguard-x/backend-bridge.js`
- FastAPI + SQLite backend with idempotent case creation, independent synthetic VMS/POS lookups, bounded POS retry, safe-hold rules, human approval/denial, mock-only action, and hash-linked audit events
- Case report endpoint and audit-chain verification endpoint
- TrueForge MCP server, agent manifest, SDK provisioning script, and investigation skill under `payguard-x/trueforge/`
- Windows local launcher: `payguard-x/start-local.ps1`
- Twelve backend workflow tests are present; the latest verified CI run passed on the earlier inspected code commit (see below)

## Run locally (Windows)
1. Download/clone this repository.
2. Open PowerShell in `payguard-x`.
3. Run `Set-ExecutionPolicy -Scope Process Bypass` if Windows blocks the local script, then `.start-local.ps1`.
4. The dashboard opens at `http://127.0.0.1:8080`; the API docs at `http://127.0.0.1:8000/docs`; TrueForge at `http://localhost:8790`.
5. Configure a model provider in TrueForge. Follow `payguard-x/trueforge/README.md` to register the MCP connector named `payguard-x` and create the agent. Use `payguard-x/trueforge/MASTER_AGENT_PROMPT.md` as the detailed build-and-verification instruction.

The dashboard's **Connected investigation workflow** panel calls the backend and persists cases in SQLite. The existing scenario laboratory is a separate browser-only demonstration; do not confuse its local traces with backend or TrueForge execution.

## TrueForge status
The repository contains the integration code, agent manifest, master prompt and live demo runbook. A successful GitHub connection does not itself prove the local MCP connector or agent is running. Verify the local TrueForge server, exact configured model, MCP connector, agent ID, native approval pause, subagent handoffs, memory provider and sandbox provider in the runtime. The manifest enables Tool Approval for the exact `apply_mock_vendor_change` tool, dynamic sub-agents, memory, context management and sandbox; these are configured intentions until runtime traces prove behavior. Skills require a functioning sandbox provider. Do not claim a capability as demonstrated from the manifest alone.

## Safety and limits
All data is synthetic. No real bank, vendor, identity, or payment APIs are connected. Mock actions only. The hash-linked audit chain is tamper-evident, not immutable against privileged database access. Reviewer-secret protection is a local demo control, not enterprise identity verification. Do not expose the API or MCP server publicly. Never commit API keys or real financial data.

## Judge-focused evidence added
- `payguard-x/docs/JUDGE_EVIDENCE_MATRIX.md` maps repository evidence to the official rubric and distinguishes configured from demonstrated capabilities.
- `payguard-x/docs/FAILURE_DRILL.md` defines success, denial, retry, missing-evidence, mismatch, source-drift, replay and audit-tampering drills.
- `payguard-x/docs/THREAT_MODEL.md` documents trust boundaries, threats, controls and residual limits.
- `payguard-x/docs/AGENT_CARD.md`, `PITCH_DECK_CONTENT.md` and `DEMO_SCRIPT.md` provide source content, not final PDF submission artifacts.
- `payguard-x/trueforge/MASTER_AGENT_PROMPT.md` contains the consolidated TrueForge build and verification prompt.
- `payguard-x/docs/REPOSITORY_COMPLETENESS_AUDIT.md` records repository coverage and outstanding submission gaps.

## Verified CI evidence
GitHub Actions run 47541404536 (PayGuard X CI, run 12) completed successfully on 2026-12-05 at commit `92a985283a8faf6cdc70f4def07e749947dc9bbe`. It ran backend tests, checked dashboard bridge JavaScript syntax, and validated the TrueForge manifest. This is not a fresh local install or live TrueForge runtime proof. Re-run CI after code changes.

## Submission work remaining
The actual TrueForge run and native approval pause must be demonstrated. The final organizer-template pitch-deck PDF, one-page Agent Card PDF, final report, and <=3-minute demo video must be generated and checked against the organizer's upload fields. Verify all required links and the public prototype URL. The complete ChatGPT conversation and every source attachment are not stored in this repository; only project files and distilled requirements actually committed are present.
