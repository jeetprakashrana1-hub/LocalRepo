# PayGuard X — Full-stack local run

## What is implemented in this branch

- FastAPI + SQLite case API and persistent audit/tool-call records.
- A browser dashboard served by the backend at `/` and `/ui/`; it reads and writes through the API rather than localStorage.
- A deterministic Python root coordinator with separate intake, evidence, VMS, POS, reconciliation, risk, and report stages.
- One bounded POS retry and SAFE_HOLD on repeated failure.
- Human approval/denial remains in the existing `POST /cases/{id}/decision` endpoint.
- An optional TrueForge Python SDK bridge. It runs an advisory turn only and never auto-approves a paused tool call.
- A read-only MCP server for synthetic VMS/POS data and a TrueForge skill pack.

The local specialist agents are executable deterministic components, not LLM subagents. TrueForge's dynamic subagents, model reasoning, context management, and approval UI are only active when a real TrueForge server and configured saved agent are connected.

## Run the application

From `payguard-x/backend`:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/`. API health: `/health`. Interactive API docs: `/docs`.

## Configure TrueForge

1. Start a local TrueForge server using the official Quickstart. The documented local default is `http://localhost:8790`.
2. In TrueForge Settings → Models, configure a model provider.
3. Run this repository's MCP server as a Streamable HTTP service. From the `payguard-x` directory, start it in a second terminal with `backend\\.venv\\Scripts\\python.exe -m mcp_server.server` on Windows (or `backend/.venv/bin/python -m mcp_server.server` on macOS/Linux). It listens on `http://127.0.0.1:8001/mcp`. In TrueForge Settings → Connectors → Add MCP Server, register that URL and expose only `read_vms_vendor_record` and `read_pos_vendor_record`. This local URL works only when TrueForge and the MCP server run on the same machine; a hosted TrueForge deployment needs a securely reachable HTTPS MCP endpoint.
4. Import/enable the skill in `skills/payguard-investigation/SKILL.md`. Skills require the agent sandbox to be enabled.
5. Create and save an agent named `payguard-investigator`. Paste the instructions from `TRUEFORGE_AGENT_INSTRUCTIONS.md`, attach the skill and read-only MCP tools, enable Dynamic sub-agents, sandbox, and context compaction. Configure Memory under Settings → Memory if available. Set tool approval to `@all` if any non-read-only tool is ever attached; this project should not attach write tools.
6. Set environment variables in the backend runtime (never commit secrets):
   - `TRUEFORGE_BASE_URL=http://localhost:8790`
   - `TRUEFORGE_AGENT_NAME=payguard-investigator`
   - `TRUEFORGE_TOKEN` only if your TrueForge server has OIDC authentication enabled.
7. Restart FastAPI. `GET /agent/status` reports whether the SDK and required configuration are present. Use **Run TrueForge advisory** from a case detail.

The TrueForge SDK usage follows the official Python SDK flow: create a session for a saved agent, then stream a turn. The bridge stops on approval/question/auth pauses and does not auto-resume or approve them.

## Important integration boundary

A successful SDK call proves that the configured TrueForge agent responded. It does not by itself prove that subagents spawned or MCP tools ran. Verify those events in the TrueForge run trace. A connected server, model provider, saved agent, MCP connector, and enabled skill must exist before describing the TrueForge capability as operational.

## Safety and demo data

All vendor/payment records are synthetic. The MCP server is read-only. The application's mock action is gated by a human decision. Do not connect real payment rails, bank accounts, vendor records, or production credentials to this prototype.

## Competition evidence to capture

- Dashboard showing API connection and case queue.
- Case detail showing VMS/POS source values and tool history.
- Agent trace showing each specialist stage.
- Scenario A: successful workflow followed by explicit human approval.
- Scenario B: POS timeout and bounded recovery.
- Scenario C: explicit denial and unchanged mock action state.
- TrueForge trace showing actual model, tool, and subagent events (only after configured).
- Audit endpoint and test output.
