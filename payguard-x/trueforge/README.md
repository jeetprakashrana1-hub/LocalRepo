# PayGuard X + TrueForge

This folder contains a real TrueForge agent manifest and SDK provisioning script. It does not claim that a TrueForge server, model provider, MCP connector, or sandbox is already configured on your computer.

## Capabilities configured in the agent
- **Tool Approval (mandatory):** the exact MCP tool `apply_mock_vendor_change` is approval-gated. Do not replace this with a generic write-label rule.
- **Sub-Agents:** dynamic sub-agents enabled; instructions define independent evidence and reconciliation/risk work.
- **Memory:** TrueForge configures memory providers under Settings → Memory. This repository cannot enable a provider or authorize its credentials remotely; connect a provider in your local instance and verify that the agent can recall only synthetic workflow lessons. Do not claim memory is active until that is shown.
- **Context engineering:** compaction and large-tool-response offloading enabled.
- **MCP tools:** PayGuard X's local MCP server exposes case creation, case reading, investigation, audit reading, and the approval-gated mock action.
- **Custom Skill:** `skills/payguard-investigation/SKILL.md` is attached by name in the agent manifest.
- **Sandbox:** enabled in the agent manifest because Skills require it. You must configure a sandbox provider in TrueForge Settings → Sandbox providers before runtime execution can use the skill. No provider credentials are included in this repository.

## Local setup
1. Install Node.js 22.14 or newer and Python dependencies from `../backend/requirements.txt`.
2. Start the FastAPI service from `../backend`: `uvicorn app.main:app --reload --port 8000`.
3. In a second terminal, start the MCP server from `../backend`: `python -m app.mcp_server`. It serves Streamable HTTP on `http://127.0.0.1:8001/mcp`.
4. Start TrueForge locally with `npx @truefoundry/trueforge@latest`, then open `http://localhost:8790`. Configure a model provider under Settings → Models.
5. Under Settings → Connectors, add a custom MCP server named exactly `payguard-x`, using the local Streamable HTTP endpoint `http://127.0.0.1:8001/mcp`.
6. From this folder run `npm install`, set `TRUEFORGE_MODEL_NAME` to the exact provider/model identifier shown in TrueForge Settings → Models, then run `npm run create-agent`.
7. Open the saved PayGuard X agent. Confirm its MCP tool list shows `apply_mock_vendor_change` with approval required. In the dashboard, first create and investigate an eligible synthetic case, then click **Prepare token for TrueForge approval**. This creates a case-bound, single-use `approval_id` for reviewer label exactly `TrueForge human approval`; copy it into the TrueForge agent conversation. Ask the agent to invoke `apply_mock_vendor_change` for that case and token. Inspect the exact tool and arguments at the native TrueForge Allow/Deny pause. If Allow is selected, the MCP tool consumes the token and records the mock action. If Deny is selected, the blocked tool call does not reach the backend; return to the dashboard and click **Record TrueForge denial** so the case report and audit trail record the observed denial. Do not use the dashboard's direct-approval button for this native TrueForge demonstration.

If TrueForge asks for connector transport/auth settings, select Streamable HTTP and local/no-auth only for localhost demo use. Never expose the local unauthenticated server to the public internet.

## Honest limits
The SDK script provisions the agent only after the user has configured a model and registered the MCP connector. This repository cannot configure a local TrueForge instance or add provider credentials remotely. The sandbox is enabled in the manifest but requires a configured provider in Settings → Sandbox providers. The skill is attached by name and will only load when the sandbox is available. Memory is a separate Settings → Memory resource, not a boolean in this agent manifest. Configure a provider and capture runtime traces before claiming sandbox, skill execution, or memory behavior as demonstrated. Verify the actual run trace and approval pause before claiming them as demonstrated.


## Approval security boundary
The backend requires a one-time approval reference bound to a case and reviewer before an approval can apply the mock action. The reference is consumed on use and cannot be replayed for another case or reviewer. The local demo API still has no authenticated identity provider: reviewer names are caller-supplied labels, not cryptographically verified identities. This is a prototype control, not production-grade authorization. Native TrueForge Tool Approval must remain enabled for the MCP action.


For the reference step, POST to `/cases/{case_id}/approval` with JSON `{"reviewer":"TrueForge human approval","reason":"Reviewed VMS/POS evidence and authorize this mock-only test"}`. Copy the returned `approval_id` to the agent. Do not issue the reference before the human has reviewed the case. For Deny, use the explicit denial flow; do not create an approval reference.


## Current official TrueForge configuration
The agent spec uses the documented API shape: `model.name`, `mcp_servers`, top-level `skills`, and `config.sandbox`, `config.dynamic_sub_agents`, and `config.context_management`. Tool Approval is set on the exact MCP tool name. Skills require sandbox enabled; sandbox provider setup is a prerequisite. Memory is enabled in the agent manifest and requires a configured provider under Settings → Memory; test it in the runtime.


For the full happy-path, denial, and recovery sequence, follow [TRUEFORGE_LIVE_DEMO_RUNBOOK.md](./TRUEFORGE_LIVE_DEMO_RUNBOOK.md). The native Deny event must be recorded in the dashboard afterwards because a denied tool call is not sent to the MCP server and there is no automatic callback from the blocked call.
