# Agent Card — PayGuard X

**Agent name:** PayGuard X Operations Agent  
**Proposition:** Trust before transaction — investigate vendor bank-detail changes before they can influence a payment workflow.

**Problem:** Finance and accounts-payable teams need to detect unauthorized, erroneous, or inconsistent vendor-account changes before downstream payment operations use the changed details.

**Primary user:** Accounts-payable / vendor-master-data reviewer.

**Input:** Synthetic vendor ID, request ID, requester, proposed account value, and explicit identity/document evidence flags.

**Tools:** PayGuard MCP tools for case creation, case reading, investigation, audit retrieval, and a mock-only action. Independent synthetic VMS and POS adapters provide comparison evidence.

**Agent workflow:** Intake → specialist evidence review → independent source reconciliation → deterministic risk policy → SAFE_HOLD or human approval → mock action only after Allow → final report and audit verification.

**Human control:** Tool Approval is mandatory for the exact consequential mock-action tool. The agent must stop at the approval checkpoint. Denial leaves the mock record unchanged.

**Sub-agents:** Intended roles are Intake & Evidence Review and Source Reconciliation & Risk Analysis. Runtime delegation must be demonstrated in TrueForge before claiming it is active.

**Memory:** Enabled in the TrueForge manifest. Memory behavior and cross-run effect must be verified in the configured runtime before claiming a demonstrated memory feature.

**Context engineering:** Compaction and large-tool-response handling are configured in the manifest. Capture a runtime trace before claiming they executed.

**MCP:** Local PayGuard X Streamable HTTP MCP server; tools documented in the repository.

**Sandbox:** Not enabled in the current manifest. Do not claim sandbox execution.

**Model:** Configured by the operator in TrueForge; exact model/provider must be filled from the actual runtime before submission.

**Data boundary:** Synthetic records only. No real banks, vendor systems, payment rails, or identity providers are connected.

**Limitations:** Not production-ready; no production authentication, no real document validation, no payment execution, and no immutable audit storage.

**Success criteria:** Correctly hold missing or conflicting evidence; recover from one transient source timeout; pause for human Allow/Deny; preserve no-action outcome on denial; produce a traceable final report.
