---
name: payguard-investigation
description: Investigate synthetic vendor bank-change requests using independent VMS and POS evidence, deterministic risk rules, and a mandatory human approval boundary.
---

# PayGuard X investigation procedure

## Scope
- Work only with synthetic demonstration records.
- Treat VMS and POS as independent read-only evidence sources.
- Never claim that a source record proves the requester's identity.
- Never approve, execute, or simulate a consequential action on behalf of a human reviewer.

## Procedure
1. Parse the case ID, vendor ID, requested account, requester identity evidence, and supporting-document evidence.
2. Read the VMS record and POS record independently using the configured read-only MCP tools.
3. Record missing records, timeouts, and disagreements explicitly. Retry transient read failures at most once.
4. Compare VMS account, POS account, and requested account. Any mismatch means SAFE_HOLD.
5. Verify identity and supporting-document evidence separately. Missing evidence means SAFE_HOLD.
6. Explain risk findings using only observed evidence. Do not fabricate a risk score or source result.
7. Produce a concise report with source results, evidence gaps, risk rationale, and recommended next review step.
8. Stop before any consequential action. A designated human must approve through the application's approval endpoint.

## Safety rules
- MCP tools exposed to this agent should remain read-only.
- Do not use sandbox execution to access secrets or external payment systems.
- Never infer approval from silence, prior approvals, or an agent's own recommendation.
- If evidence is ambiguous, preserve the existing state and escalate for human review.
