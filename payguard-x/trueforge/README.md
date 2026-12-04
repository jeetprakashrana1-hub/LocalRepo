# PayGuard X + TrueForge

This folder contains a real TrueForge agent manifest and SDK provisioning script. It does not claim that a TrueForge server, model provider, MCP connector, or sandbox is already configured on your computer.

## Capabilities configured in the agent
- **Tool Approval (mandatory):** the exact MCP tool `apply_mock_vendor_change` is approval-gated. Do not replace this with a generic write-label rule.
- **Sub-Agents:** dynamic sub-agents enabled; instructions define independent evidence and reconciliation/risk work.
- **Memory:** enabled in TrueForge runtime.
- **Context engineering:** compaction and large-tool-response offloading enabled.
- **MCP tools:** PayGuard X's local MCP server exposes case creation, case reading, investigation, audit reading, and the approval-gated mock action.
- **Custom Skill source:** `skills/payguard-investigation/SKILL.md` is included in the repository but is not attached to the runtime. Current TrueForge docs require sandbox to be enabled to attach Skills; do not claim the skill is active while sandbox is disabled.
- **Sandbox:** disabled in this starter manifest because a configured sandbox provider (currently Daytona) is not assumed. Do not claim sandbox execution is enabled.

## Local setup
1. Install Node.js 22.14 or newer and Python dependencies from `../backend/requirements.txt`.
2. Start the FastAPI service from `../backend`: `uvicorn app.main:app --reload --port 8000`.
3. In a second terminal, start the MCP server from `../backend`: `python -m app.mcp_server`. It serves Streamable HTTP on `http://127.0.0.1:8001/mcp`.
4. Start TrueForge locally with `npx @truefoundry/trueforge`, then open `http://localhost:8790`. Configure a model provider under Settings → Models.
5. Under Settings → Connectors, add a custom MCP server named exactly `payguard-x`, using the local Streamable HTTP endpoint `http://127.0.0.1:8001/mcp`.
6. From this folder run `npm install`, set `TRUEFORGE_MODEL_NAME` to the exact provider/model identifier shown in TrueForge Settings → Models, then run `npm run create-agent`.
7. Open the saved PayGuard X agent. Confirm its MCP tool list shows `apply_mock_vendor_change` with approval required. The tool requires a case-bound, single-use `approval_id` created by the explicit human approval endpoint; it fails closed without one. For a TrueForge demonstration, have the reviewer issue the approval reference through the API with reviewer label exactly `TrueForge human approval` and copy the returned reference into the agent conversation. Then invoke the action tool with that reference and capture the native TrueForge Allow/Deny pause. A native TrueForge Allow is an additional gate, not a substitute for the case-bound backend approval reference.

If TrueForge asks for connector transport/auth settings, select Streamable HTTP and local/no-auth only for localhost demo use. Never expose the local unauthenticated server to the public internet.

## Honest limits
The SDK script provisions the agent only after the user has configured a model and registered the MCP connector. This repository cannot configure a local TrueForge instance or add provider credentials remotely. The sandbox capability is not enabled in this manifest. Tool Approval, Sub-Agents, Memory, Context Engineering, and MCP tools are configured in the agent spec; actual runtime behavior still needs a live run and trace. The SKILL.md is not attached. Verify the actual run trace and approval pause before claiming them as demonstrated.


## Approval security boundary
The backend requires a one-time approval reference bound to a case and reviewer before an approval can apply the mock action. The reference is consumed on use and cannot be replayed for another case or reviewer. The local demo API still has no authenticated identity provider: reviewer names are caller-supplied labels, not cryptographically verified identities. This is a prototype control, not production-grade authorization. Native TrueForge Tool Approval must remain enabled for the MCP action.


For the reference step, POST to `/cases/{case_id}/approval` with JSON `{"reviewer":"TrueForge human approval","reason":"Reviewed VMS/POS evidence and authorize this mock-only test"}`. Copy the returned `approval_id` to the agent. Do not issue the reference before the human has reviewed the case. For Deny, use the explicit denial flow; do not create an approval reference.
