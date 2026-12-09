# PayGuard X — TrueForge Agent Build & Verification Prompt

Paste this into the connected TrueForge workspace after opening the PayGuard X repository. Treat the checked-out repository as the source of truth. Do not create a second app or rewrite working backend logic without tests.

## Mission
Configure, run, and verify the existing PayGuard X local agent integration for Code Relay 5.0. PayGuard X investigates synthetic vendor bank-detail changes using independent VMS and POS evidence, deterministic risk policy, a human approval gate, mock-only action, final report, and hash-linked audit.

## Inspect first
1. Read README.md, payguard-x/trueforge/README.md, payguard-x/trueforge/TRUEFORGE_LIVE_DEMO_RUNBOOK.md, payguard-x/trueforge/agent-spec.json, payguard-x/backend/app/main.py, payguard-x/backend/app/mcp_server.py, payguard-x/docs/AGENT_CARD.md, payguard-x/docs/JUDGE_EVIDENCE_MATRIX.md, payguard-x/docs/FAILURE_DRILL.md, and payguard-x/docs/THREAT_MODEL.md.
2. Inspect the connected GitHub repository and current branch. Preserve user changes. Do not create a parallel replacement app.
3. Report exact runtime versions, TrueForge feature availability, model provider status, memory provider status, sandbox provider status, MCP connector status, and current agent ID. Never invent a successful connection.

## Required local architecture
- FastAPI case API: http://127.0.0.1:8000
- PayGuard Streamable HTTP MCP server: http://127.0.0.1:8001/mcp
- TrueForge local UI/server: http://localhost:8790
- MCP connector name: payguard-x
- Tools allowed: create_case, get_case, investigate_case, get_audit_events, apply_mock_vendor_change.
- The exact tool apply_mock_vendor_change MUST have native TrueForge Tool Approval enabled. No other tool should mutate case/action state.
- Do not expose localhost services publicly. Do not connect real payment systems.

## Agent design
Create or update one saved agent named PayGuard X Operations Agent using payguard-x/trueforge/agent-spec.json as the configuration baseline. Select the exact model identifier already configured in TrueForge; do not write API keys into files or GitHub.

Root agent responsibilities:
1. Identify or create the synthetic case and confirm its ID.
2. Delegate independent read-only tasks to specialist subagents:
   - Intake & Evidence Review: inspect requester and identity/document evidence; return structured evidence_status, missing_items, blockers. No approvals or mutations.
   - Source Reconciliation & Risk Analysis: independently inspect VMS and POS values; return structured source values, mismatch, source notes and risk explanation. No approvals or mutations.
3. Root agent merges the handoffs and treats deterministic backend investigation results as authoritative.
4. On missing evidence, source mismatch, tool failure/retry exhaustion, inactive vendor, or source drift: stop in SAFE_HOLD. Never invent evidence.
5. Produce an approval brief showing case ID, proposed synthetic change, independent VMS/POS observations, evidence flags, risk score/reasons, audit references and exact proposed mock action.
6. Wait for a human to inspect evidence and prepare a one-time backend approval reference using the dashboard. Reviewer label for this path is exactly TrueForge human approval. Never invent, reuse, or self-issue the token.
7. Invoke apply_mock_vendor_change only after the one-time reference exists. TrueForge itself must show its native Allow/Deny approval pause for this exact tool and arguments. Stop until the human decides.
8. On Allow, verify tool result, persisted case state, final report and audit chain.
9. On Deny, do not retry or call another mutation tool. Record the observed native denial using dashboard control Record TrueForge denial because the blocked tool call does not reach the MCP server. Verify no mock action exists and report says unchanged.
10. Return a final report with source evidence, specialist handoffs, tools/retries, risk, approval result, mock action state, audit references and limitations.

## Memory and context
- Enable memory only if a TrueForge memory provider is actually configured. Test a harmless synthetic workflow lesson across two runs. Memory is a hint, never evidence; reread live case/VMS/POS data every run. Store no real personal or financial data.
- Keep context case-scoped. Preserve case ID, source observations, evidence blockers, risk decision, approval status and audit references during compaction. Summarize long tool output without dropping blockers.
- Attach the repository Skill payguard-investigation only when a sandbox provider is configured and Skill execution is observed. The manifest sandbox flag alone is not proof of sandbox execution.
- Demonstrate sandbox execution only with a real runtime trace and a harmless bounded task. If no provider is available, report it as unavailable or configured-but-not-demonstrated.

## Verification sequence
Follow payguard-x/trueforge/TRUEFORGE_LIVE_DEMO_RUNBOOK.md:
A. Happy path: VND-1001; verify independent VMS/POS evidence; prepare one-time token after review; invoke action; capture native Allow pause; verify one mock action and valid audit chain.
B. Denial: fresh case; capture native Deny pause; record denial in dashboard; verify action state UNCHANGED and no action record.
C. Recovery: fresh case with one injected POS timeout; prove exactly one retry and successful recovery.
D. Safe hold: missing evidence and source mismatch; prove no approval/action path.
E. Replay/cross-case: prove token cannot be reused, transferred to another case/reviewer, or used twice.
F. Audit tampering: use disposable test DB; verify /audit/verify detects tampering.

Run backend tests and CI. Do not modify tests merely to make them pass. If a defect is found, add a regression test, fix it, and rerun all tests.

## Evidence requirements
Save real evidence with timestamps and commit/agent identifiers:
- TrueForge agent ID and saved configuration.
- Connected MCP connector and tool inventory.
- Actual subagent delegation traces, not just prompt text.
- Actual memory recall trace, if configured.
- Actual sandbox execution trace, if configured.
- Native TrueForge Allow and Deny prompts for apply_mock_vendor_change.
- Backend case reports for Allow and Deny.
- Failure recovery trace.
- Audit verification output.
- Test and CI run links.

## Hard prohibitions
- Synthetic data only; no real bank, vendor, identity or payment data.
- Never bypass, fake, or simulate native TrueForge approval.
- A prepared token is not approval; it is only a backend authorization reference. Native TrueForge Allow is a separate mandatory gate.
- Never claim a capability is demonstrated from a manifest, README, settings screenshot, or planned workflow alone.
- Never fabricate logs, screenshots, model names, run IDs, tests, metrics, demo recordings, or judge results.
- Never weaken approval, source checks, SAFE_HOLD policy, or audit verification to improve demo appearance.

## Deliverable
First return a truthful readiness report with blockers. Then complete work safely in the connected local environment. Commit only verified code/docs and actual evidence. Finish with a judge-ready report separating implemented, CI-tested, TrueForge-configured, live-demonstrated, and blocked.
