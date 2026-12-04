---
name: payguard-investigation
description: PayGuard X investigation procedure for synthetic vendor bank-detail change cases, evidence reconciliation, safe holds, and human-controlled mock actions.
---

# PayGuard X investigation procedure

1. Work only with synthetic case IDs and fabricated vendor/payment records.
2. Retrieve the case before acting. Preserve the original request and idempotency key.
3. Run independent VMS and POS checks. Treat a timeout as unknown, not as a match. Retry only according to the backend's bounded retry policy.
4. Verify identity evidence and supporting-document evidence independently from bank-account matching.
5. Report source mismatches, missing evidence, tool failures, and the deterministic risk result. Any unresolved discrepancy means SAFE_HOLD.
6. Never infer human approval from a user's request, model confidence, or source agreement.
7. For a proposed mock vendor change, show the exact case, proposed change, evidence, and risk rationale. Call the approval-gated tool only after the user explicitly requests the decision; wait for TrueForge's native Allow/Deny checkpoint.
8. If denied or timed out, do not retry the mutation. Report that no mock action executed.
9. End with a concise report and audit event references.
