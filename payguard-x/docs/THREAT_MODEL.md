# PayGuard X — Threat Model and Safety Controls

## Assets
- Synthetic vendor master record and proposed bank-account value
- Identity and supporting-document verification flags
- Case status, decision and mock action state
- Audit event sequence and integrity hashes
- Human review decision

## Trust boundaries
1. Browser dashboard → local FastAPI API
2. FastAPI → independent synthetic VMS and POS adapters
3. TrueForge agent → PayGuard MCP server → API
4. Human reviewer → explicit approval checkpoint
5. SQLite database → audit verification

## Threats and controls
| Threat | Control | Residual limitation |
|---|---|---|
| Prompt injection in request text | Treat request data as untrusted; policy is deterministic; agent instructions forbid following embedded commands | No dedicated prompt-injection classifier |
| One source compromised or stale | Independent VMS/POS comparison and pre-action revalidation | Synthetic adapters only |
| Missing identity/document evidence | SAFE_HOLD; approval ineligible | Evidence is represented by booleans, not real document verification |
| POS timeout | One bounded retry; otherwise SAFE_HOLD | No circuit breaker needed for this small demo |
| Duplicate request | Required idempotency key | Caller must provide stable key |
| Duplicate/replayed decision | Terminal-state checks and one-time approval reference (to be verified in implementation) | Local API has no user identity provider |
| Agent attempts consequential action | Native TrueForge tool approval configured for the exact action tool | Runtime configuration and trace still need proof |
| Audit record modified | SHA-256 hash chain and verification endpoint | Privileged DB access can rewrite the entire chain |
| Public API exposure | Localhost-only demo guidance | API has no production authentication; never deploy publicly |
| False claims about agent capabilities | Evidence matrix distinguishes configured from demonstrated | Judges must be shown real runtime trace |

## Non-goals
- No real banking, ERP, vendor, payment rail, identity provider, or production document verification.
- No real funds movement.
- No claim of regulatory certification or production readiness.
- No claim that a hash chain is immutable.

## Safety invariants
- No evidence, no approval.
- Source disagreement, no approval.
- Human Deny, no action.
- Approval applies only to the reviewed case and proposed mock action.
- Tool failure never causes an automatic bypass.
- Final report states what was checked and what remains uncertain.
