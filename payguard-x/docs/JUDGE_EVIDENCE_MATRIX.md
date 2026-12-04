# PayGuard X — Judge Evidence Matrix

This matrix separates implemented behavior, configured intent, and evidence that must be captured during a real run. A configuration file is not proof of runtime behavior.

| Official rubric area | What judges should see | Evidence in repository | Live proof still required |
|---|---|---|---|
| Agent design (30) | Clear plan, specialist handoffs, tool selection, deterministic policy boundary, concise report | `trueforge/agent-spec.json`, `skills/payguard-investigation/SKILL.md`, MCP server | TrueForge trace showing actual specialist agents, handoffs and tool calls |
| Problem & agent fit (20) | Vendor bank-change fraud / error prevention before payment data changes | PRD and synthetic VMS/POS scenario | Explain target operator and where PayGuard sits in workflow |
| Safety & failure design (20) | Mandatory human pause, denial leaves state unchanged, safe hold on missing/mismatched evidence, bounded retry | Backend policy, tests, failure drill | TrueForge Allow and Deny traces; show no action after Deny |
| Architecture & feasibility (15) | One coherent app, independent source adapters, API/DB, MCP boundary, local run | Backend, dashboard bridge, launcher, architecture docs | Fresh install and successful local run |
| Report & UX (10) | Case status, source evidence, risk rationale, approval result, audit trail | Dashboard and report endpoint | Record screen capture of complete run |
| Clarity (5) | Narrow problem, measurable outcome, honest limits | Pitch outline, Agent Card source | 3-minute demo and concise narration |

## Truth labels
- **Implemented in repository:** code and tests exist; still subject to a clean run.
- **Configured, not runtime-verified:** declared in TrueForge manifest or setup guide.
- **Demonstrated:** only after a timestamped run trace or screen recording is captured.
- **Not implemented:** sandbox execution is currently disabled; do not claim it.

## Prototype gate
Before submission, capture (1) one successful human Allow, (2) one human Deny with no action, (3) one failure recovery, (4) final report, and (5) audit verification. Never fabricate traces, screenshots, metrics, or judge outcomes.
