# PayGuard X — Pitch Deck Content (10-slide maximum)

> Transfer this content into the organiser's official template. This source document is not itself the official template or a submission PDF.

## 1. PayGuard X — Trust before transaction
An AI operations agent that investigates vendor bank-detail changes before they can influence payment workflows. Prototype uses synthetic systems and mock-only actions.

## 2. The problem
A vendor bank-detail change can be fraudulent, mistaken, or inconsistent across internal records. A downstream payment workflow should not trust a single request or a single source of truth.

## 3. Target user and workflow fit
Primary user: accounts-payable and vendor-master-data reviewers. PayGuard sits between a change request and downstream use of the new vendor account. It does not replace ERP or payment execution.

## 4. Product experience
Create a case; inspect identity/document evidence; compare independent VMS and POS records; calculate deterministic risk; route eligible cases to human review; generate final report and audit trail.

## 5. Agent workflow
Intake → Evidence Review sub-agent → Source Reconciliation/Risk sub-agent → MCP tool calls → deterministic policy → SAFE_HOLD or human approval → mock action only after Allow → final report.

## 6. Architecture
Browser dashboard → FastAPI case API → SQLite case/audit store. Independent synthetic VMS and POS adapters feed deterministic risk policy. TrueForge agent connects through a local Streamable HTTP MCP server. Human approval is an explicit boundary before the mock action.

## 7. TrueForge capability map
- Tool Approval: mandatory; exact mock-action tool configured for approval.
- Sub-Agents: two specialist roles specified; runtime proof required.
- Memory: enabled in manifest; runtime behavior proof required.
- Context Engineering: compaction and large-tool-response handling configured; runtime proof required.
- MCP Tools: local MCP server; custom SKILL.md source is present but not attached because TrueForge requires sandbox for Skills.
- Sandboxed Code Execution: not enabled; do not claim. The custom SKILL.md is not attached until a sandbox provider is configured.

## 8. Safety and failure drill
Missing evidence or source mismatch → SAFE_HOLD. POS timeout → one bounded retry. Source drift before action → block. Human Deny → action state unchanged. Hash-linked audit → verification endpoint. No real payment execution.

## 9. Feasibility and validation
Single FastAPI service, SQLite, browser dashboard, independent mock adapters, MCP server and local TrueForge setup. Automated tests cover idempotency, evidence gates, retry, denial, mismatch and audit integrity; add adversarial tests and run clean CI before submission.

## 10. Outcome and honest limits
PayGuard makes the change-review decision explainable and auditable before downstream use. Prototype is synthetic, local and not production-ready. No real bank/payment integration, no production authentication, and no sandbox claim. Demo should show one real TrueForge approval and final report.
