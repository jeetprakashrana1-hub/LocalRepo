# PayGuard X — 3-Minute Prototype Demo Script

**Recording rule:** Record a real run. Do not splice in invented logs or imply that a local browser simulation is a TrueForge runtime trace.

| Time | Screen / action | Narration |
|---|---|---|
| 0:00–0:20 | Dashboard overview | “PayGuard X investigates vendor bank-detail changes before those details can influence a payment workflow. This prototype uses synthetic records only.” |
| 0:20–0:45 | Create VND-1001 case with both evidence flags | “The request is only an input. We verify it against two independent source adapters.” |
| 0:45–1:10 | Show VMS/POS values, risk and audit | “The policy compares both sources and the requested value. Missing or conflicting evidence goes to SAFE_HOLD.” |
| 1:10–1:35 | TrueForge agent trace and native approval pause | “The agent has selected the mock action, but the tool is paused for a human decision. Nothing consequential runs automatically.” |
| 1:35–1:55 | Human Allow, then show completed report | “After explicit Allow, only the synthetic mock action runs. The final report records the decision and action state.” |
| 1:55–2:20 | Second case; choose Deny | “A human can deny. The action remains unchanged and the denial is recorded.” |
| 2:20–2:40 | Timeout scenario | “A transient POS timeout receives one bounded retry. If evidence remains unavailable, the case stays on hold.” |
| 2:40–3:00 | Audit verification and limitations | “The audit chain verifies. This is a local synthetic prototype, not a production payment system. Sandbox execution is not enabled.” |

## Before recording
- Confirm the actual TrueForge agent and MCP connector are running.
- Capture the native approval pause and denial, not only the dashboard's local approval buttons.
- Use a clean synthetic database.
- Show the final report and audit verification.
- Keep the video under 3 minutes and check audio/readability.


## TrueForge approval-reference handoff
For an Allow demonstration, the human reviewer first reviews the case and issues a one-time reference via `POST /cases/{case_id}/approval` using reviewer label `TrueForge human approval`. The human copies that reference into the TrueForge conversation. The agent then invokes `apply_mock_vendor_change`; TrueForge must show its own native Allow/Deny pause. This two-step prototype handoff is deliberately explicit. Reviewer labels are not authenticated identities in this local demo.
