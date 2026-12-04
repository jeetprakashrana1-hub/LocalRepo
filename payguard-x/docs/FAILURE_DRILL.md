# PayGuard X — Failure Drill

All drills use synthetic records. Reset the local SQLite database between rehearsals if a clean baseline is needed.

## Drill A — Complete evidence and human Allow
1. Create a case for VND-1001 with requested account ACCT-4812 and both evidence flags true.
2. Investigate. VMS and POS must independently return ACCT-4812.
3. Policy should return AWAITING_APPROVAL with a low risk score.
4. Pause at the human approval checkpoint. Reviewer examines both source values and evidence.
5. Human allows the exact mock action.
6. Final report must show COMPLETED, decision APPROVED, action state MOCK_CHANGE_APPLIED, and linked audit events.

Expected invariant: no mock action before explicit human approval.

## Drill B — Human Deny
1. Create and investigate an otherwise eligible case.
2. At the approval checkpoint choose Deny and enter a reason.
3. Refresh the case and report.

Expected invariant: decision DENIED, status BLOCKED, action state UNCHANGED, and a HUMAN_DENIED / NOT_EXECUTED audit record. The action must not be retried.

## Drill C — POS timeout and bounded recovery
1. Create a valid case and enable the synthetic POS timeout.
2. First POS read times out; one retry succeeds.
3. Continue only after the second read supplies evidence.

Expected invariant: tool history records TIMEOUT then SUCCESS; exactly one retry; no approval request while evidence is incomplete.

## Drill D — Missing evidence
1. Create a case with identity evidence false or document evidence false.
2. Investigate.

Expected invariant: SAFE_HOLD; no approval control; no mock action.

## Drill E — Source mismatch
Use VND-1002, whose synthetic VMS and POS records disagree, or submit a requested account that does not match the source records.

Expected invariant: elevated risk / SAFE_HOLD; explain the conflicting values; no approval.

## Drill F — Pre-action source change
1. Investigate an eligible case.
2. Change one synthetic source record before the human decision (test-only fixture).
3. Attempt approval.

Expected invariant: pre-action revalidation detects drift and moves the case to SAFE_HOLD. No action is applied.

## Drill G — Duplicate and replay
1. Submit the same idempotency key twice.
2. Attempt a second decision after a terminal decision.

Expected invariant: one case for the key; terminal decisions cannot be replayed.

## Drill H — Audit tampering
Modify an audit event in a disposable test database, then call `/audit/verify`.

Expected invariant: verification reports invalid and the first broken sequence. Hash chaining is tamper-evident, not immutable against a privileged database administrator.

## Demo narration
“PayGuard does not move money. It validates a proposed vendor-account change against two independent synthetic records, applies deterministic evidence policy, pauses for a human, and records whether the mock action was allowed or denied. If evidence is missing, sources disagree, a tool fails, or the records change before execution, it holds.”
