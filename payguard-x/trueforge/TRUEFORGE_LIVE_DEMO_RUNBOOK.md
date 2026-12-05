# PayGuard X — TrueForge live demonstration runbook

This runbook is for a **local synthetic demo**. It does not connect to real banks, vendors, or payment rails.

## What must be configured first

- Windows with Python 3 and Node.js 22.14+.
- A model provider configured in the local TrueForge UI (Settings → Models).
- A sandbox provider configured in TrueForge (Settings → Sandbox providers). The Skill will not execute without a supported provider.
- A Memory provider configured in TrueForge (Settings → Memory) if demonstrating Memory.
- The local MCP connector named exactly `payguard-x`, using Streamable HTTP at `http://127.0.0.1:8001/mcp`.
- The configured model identifier copied exactly from TrueForge Settings → Models.

## Start local services

From PowerShell:

```powershell
cd <path-to-repository>\payguard-x
Set-ExecutionPolicy -Scope Process Bypass
.\start-local.ps1
```

The launcher opens the dashboard, API docs, and TrueForge. Keep all launched terminal windows open. Paste the generated reviewer secret into the dashboard's reviewer-secret field. Do not publish it or commit it.

Check:
- Dashboard: `http://127.0.0.1:8080`
- API health: `http://127.0.0.1:8000/health`
- MCP endpoint: `http://127.0.0.1:8001/mcp`
- TrueForge: `http://localhost:8790`

If dependency installation fails, stop and resolve that error before continuing; do not claim the agent is running.

## Provision the agent

In a separate PowerShell window:

```powershell
cd <path-to-repository>\payguard-x\trueforge
npm install
$env:TRUEFORGE_MODEL_NAME = "<exact model identifier from TrueForge Settings → Models>"
npm run create-agent
```

The SDK bootstrap is a repository integration attempt; verify the returned agent ID and inspect the created agent in the TrueForge UI. If the SDK call fails, capture the exact error and do not claim provisioning succeeded.

In TrueForge Settings → Connectors, register the MCP server:
- Name: `payguard-x`
- Transport: Streamable HTTP
- URL: `http://127.0.0.1:8001/mcp`
- Local/no-auth only for localhost demo use

Open the created PayGuard X agent and verify that `apply_mock_vendor_change` is listed with native Tool Approval required.

## Scenario A — native approval and successful mock action

1. In the dashboard, connect to the API.
2. Create a case using vendor `VND-1001`, requested account `ACCT-4812`, and both evidence checkboxes enabled. Do not inject the timeout for this happy-path scenario.
3. Confirm the case reaches `AWAITING_APPROVAL` and that the independent VMS/POS values match.
4. In the dashboard, click **Prepare token for TrueForge approval**. This records a case-bound, single-use backend authorization reference for reviewer `TrueForge human approval`. Copy the approval ID shown.
5. In the TrueForge agent chat, send the case ID and approval ID and ask the agent to read/investigate the case, then call `apply_mock_vendor_change` for that exact case with the supplied approval ID and a concise reason.
6. When TrueForge displays its native Allow/Deny approval prompt, inspect the exact tool and arguments. Select **Allow** only for this synthetic test.
7. Verify the tool result reports the mock action, then return to the dashboard and refresh the case.
8. Open the final report and `/audit/verify`. Confirm status `COMPLETED`, decision `APPROVED`, action state `MOCK_CHANGE_APPLIED`, and valid audit chain.

Important: there are two distinct gates in this prototype: the reviewer prepares a backend token bound to the case, and TrueForge independently pauses for native tool approval. Do not issue the backend token before the reviewer has examined the evidence.

## Scenario B — native denial

1. Create a second eligible case with the same verified synthetic happy-path data.
2. Prepare a token as above, then ask the agent to invoke `apply_mock_vendor_change`.
3. At the TrueForge native approval prompt, select **Deny**.
4. Confirm the tool was not executed in the TrueForge trace.
5. Return to the dashboard and click **Record TrueForge denial**. This records the observed denial in PayGuard's case state and audit trail. This manual recording is necessary because a denied native tool call does not invoke the MCP server, so the backend cannot receive an automatic callback from the blocked call.
6. Refresh the report. Confirm decision `DENIED`, action state `UNCHANGED`, and audit event `MOCK_ACTION / NOT_EXECUTED`.

Never click **Approve directly in dashboard** during these TrueForge-native scenarios; that button is a separate backend-only demo path.

## Scenario C — safe recovery

Create a new case with **Inject one POS timeout** enabled. Confirm the first POS attempt times out, the bounded retry succeeds, and the final report includes the retry. For a missing-evidence or mismatch case, confirm `SAFE_HOLD` and that no approval action is offered.

## Evidence to capture for judges

- TrueForge agent identity and configured model.
- MCP connector and tool list.
- Native approval prompt showing `apply_mock_vendor_change` and exact arguments.
- Native Allow trace and resulting synthetic action.
- Separate native Deny trace showing the tool did not execute.
- Dashboard denial record and unchanged action state.
- Final report and valid audit verification.
- Sub-agent handoff and Skill/sandbox/Memory traces only if those capabilities actually ran successfully.

## Stop conditions / honest claims

- If TrueForge cannot start, model setup fails, MCP connector cannot connect, the agent cannot call tools, or native approval does not appear, stop and report the exact failure.
- Do not substitute dashboard-only approval for a TrueForge native approval demonstration.
- Do not claim Sub-Agents, Memory, Skill execution, sandbox execution, or context compaction as demonstrated without runtime traces.
- Do not expose the API or MCP server publicly. This is a local synthetic prototype; reviewer-secret authentication is not production identity management.
