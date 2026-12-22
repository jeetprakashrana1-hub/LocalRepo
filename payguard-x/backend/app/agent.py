"""PayGuard X root operations agent.

A deterministic, reproducible planner/executor that investigates a synthetic
vendor bank-detail change case. The root agent builds a bounded context, delegates
to specialized sub-agents (intake, evidence, source reconciliation, risk, policy,
report), uses independent read-only synthetic VMS/POS tools, records persistent
memory lessons and writes every step to the hash-chained audit log.

No external model or payment provider is required. No real payment is executed.
The only mutating action is `apply_mock_vendor_change`, which requires a one-time
human approval reference a reviewer must obtain from the authenticated endpoint.
"""
import json
import re

from . import store
from .tools import VENDOR_DIRECTORY, ToolError

CONTEXT_BUDGET_CHARS = 6000
AUDIT_HISTORY_COMPACT_THRESHOLD = 25
DEFAULT_RETRY_LIMIT = 1
EVIDENCE_REF_PATTERN = re.compile(r"^(IDV|DOC)-(\d{4})-([A-Z0-9]{4,8})$")
EVIDENCE_KINDS = {
    "identity": {"column": "identity_ok", "ref_column": "identity_ref", "prefix": "IDV"},
    "document": {"column": "document_ok", "ref_column": "document_ref", "prefix": "DOC"},
}
ACCOUNT_PATTERN = re.compile(r"^ACCT-[A-Z0-9]{4,16}$")

TOOL_CATALOG = [
    {"name": "vms.read_vendor_bank_record", "system": "VMS", "mutating": False,
     "description": "Read the vendor-master bank account for a vendor (synthetic)."},
    {"name": "pos.read_payment_bank_record", "system": "POS", "mutating": False,
     "description": "Read the payment-operations bank account for a vendor (synthetic)."},
    {"name": "evidence.validate_evidence", "system": "EVIDENCE", "mutating": False,
     "description": "Validate declared identity/document evidence and optional artifact references."},
    {"name": "risk.score_case", "system": "RISK", "mutating": False,
     "description": "Deterministic risk score and reasons from validated facts."},
    {"name": "policy.evaluate", "system": "POLICY", "mutating": False,
     "description": "Decide AWAITING_APPROVAL or SAFE_HOLD from evidence, reconciliation and tool results."},
    {"name": "case.get", "system": "CASE", "mutating": False,
     "description": "Read persisted case state, evidence and audit references."},
    {"name": "apply_mock_vendor_change", "system": "MOCK_ACTION", "mutating": True,
     "description": "Apply the synthetic mock change. Requires a one-time human approval reference."},
]

AGENT_REGISTRY = [
    {"name": "root_coordinator", "role": "Plans, builds bounded context, delegates to sub-agents, reconciles results, enforces policy and records the trace.",
     "tools": ["context.build", "handoff.dispatch", "memory.recall", "memory.save", "audit.append"], "mutating": False},
    {"name": "intake_agent", "role": "Validates and normalises case intake fields and flags structural issues.",
     "tools": ["vms.directory"], "mutating": False},
    {"name": "evidence_agent", "role": "Validates identity and document evidence claims and artifact references; detects missing, invalid and contradictory evidence.",
     "tools": ["evidence.validate_evidence"], "mutating": False},
    {"name": "source_recon_agent", "role": "Queries VMS and POS independently, performs bounded retry on transient POS timeout, detects mismatches and source drift.",
     "tools": ["vms.read_vendor_bank_record", "pos.read_payment_bank_record"], "mutating": False},
    {"name": "risk_agent", "role": "Computes deterministic risk score and explainable reasons from validated facts.",
     "tools": ["risk.score_case"], "mutating": False},
    {"name": "policy_agent", "role": "Determines case eligibility, status and the approval-gated proposal.",
     "tools": ["policy.evaluate"], "mutating": False},
    {"name": "report_agent", "role": "Composes the traceable synthetic investigation report with evidence, tool attempts and audit references.",
     "tools": ["report.compose"], "mutating": False},
]

POLICY = {
    "approval_required_for": ["apply_mock_vendor_change"],
    "safe_hold_on": ["missing_evidence", "invalid_or_contradictory_evidence", "source_mismatch", "tool_failure_unrecovered", "source_drift"],
    "max_pos_retries": DEFAULT_RETRY_LIMIT,
    "synthetic_only": True,
}


def _case_dict(case_id):
    with store.db() as connection:
        row = connection.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
    return dict(row) if row else None


def _load_audit_events(case_id):
    with store.db() as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT seq,actor,event,detail,created_at FROM audit WHERE case_id=? ORDER BY seq",
                (case_id,),
            )
        ]


# --------------------------------------------------------------------------
# Context engineering
# --------------------------------------------------------------------------
def build_context(case, lessons, events, budget_chars=CONTEXT_BUDGET_CHARS):
    """Assemble a scoped, bounded context for the current case.

    Large audit histories are compacted to counts, transitions and blocker
    events. Safety blockers and current case facts are never dropped.
    """
    lesson_lines = [lesson["lesson"] for lesson in lessons]
    by_event = {}
    for event in events:
        by_event[event["event"]] = by_event.get(event["event"], 0) + 1
    blocker_names = {
        "ACTION_BLOCKED", "VMS_FAILURE", "POS_TIMEOUT", "POS_FAILURE",
        "PRE_APPROVAL_CHECK_FAILED", "PRE_ACTION_CHECK_FAILED", "POLICY_SAFE_HOLD",
    }
    blockers = [
        {"seq": event["seq"], "event": event["event"], "detail": event["detail"]}
        for event in events
        if event["event"] in blocker_names
    ][-3:]
    transitions = [
        {"seq": event["seq"], "event": event["event"], "detail": event["detail"]}
        for event in events
        if event["event"] in {"CASE_CREATED", "CASE_STATUS_CHANGED", "HUMAN_APPROVED", "HUMAN_DENIED"}
    ][-4:]
    context = {
        "case": {
            "id": case["id"],
            "vendor_id": case["vendor_id"],
            "request_id": case["request_id"],
            "requested_account": case["requested_account"],
            "declared_identity_evidence": bool(case.get("identity_ok")),
            "declared_document_evidence": bool(case.get("document_ok")),
            "identity_ref": case.get("identity_ref"),
            "document_ref": case.get("document_ref"),
            "status": case["status"],
            "decision": case["decision"],
            "action_state": case["action_state"],
            "prior_vms_account": case.get("vms_account"),
            "prior_pos_account": case.get("pos_account"),
        },
        "audit_summary": {
            "total_events": len(events),
            "counts_by_event": by_event,
            "recent_transitions": transitions,
            "recent_blocker_events": blockers,
        },
        "memory_hints": lesson_lines[:5],
        "memory_hint_count": len(lesson_lines),
        "tool_catalog": TOOL_CATALOG,
        "policy": POLICY,
    }
    estimated = len(json.dumps(context))
    compacted = False
    dropped = 0
    long_history = len(events) > AUDIT_HISTORY_COMPACT_THRESHOLD

    def compact():
        nonlocal compacted, dropped, estimated
        compacted = True
        if len(context["memory_hints"]) > 2:
            dropped += len(context["memory_hints"]) - 2
            context["memory_hints"] = context["memory_hints"][:2]
            context["memory_hint_count"] = len(context["memory_hints"])
        context["tool_catalog"] = [
            {"name": tool["name"], "system": tool["system"], "mutating": tool["mutating"]}
            for tool in TOOL_CATALOG
        ]
        estimated = len(json.dumps(context))

    if estimated > budget_chars or long_history:
        compact()
    if estimated > budget_chars or long_history:
        context["audit_summary"]["counts_by_event"] = {
            key: value for key, value in context["audit_summary"]["counts_by_event"].items()
            if value >= 2
        }
        context["audit_summary"]["compacted"] = True
        context["audit_summary"]["dropped_event_count"] = max(0, len(events) - len(transitions) - len(blockers))
        estimated = len(json.dumps(context))
    if estimated > budget_chars and len(context["memory_hints"]) > 0:
        dropped += len(context["memory_hints"])
        context["memory_hints"] = []
        context["memory_hint_count"] = 0
        estimated = len(json.dumps(context))
    context["estimated_chars"] = estimated
    context["budget_chars"] = budget_chars
    context["compacted"] = compacted or estimated > budget_chars
    context["dropped_context_items"] = dropped
    return context


# --------------------------------------------------------------------------
# Specialized sub-agents
# --------------------------------------------------------------------------
class IntakeAgent:
    name = "intake_agent"

    def run(self, case):
        issues = []
        warnings = []
        vendor = (case.get("vendor_id") or "").strip()
        if vendor not in VENDOR_DIRECTORY:
            issues.append({"code": "VENDOR_UNKNOWN", "detail": f"Vendor {vendor!r} is not in the synthetic vendor directory."})
        if not ACCOUNT_PATTERN.match(case.get("requested_account") or ""):
            issues.append({"code": "ACCOUNT_FORMAT_INVALID", "detail": "Requested account has an unexpected synthetic format."})
        if len((case.get("request_id") or "").strip()) < 3:
            issues.append({"code": "REQUEST_ID_INVALID", "detail": "Request identifier is too short."})
        if len((case.get("requester") or "").strip()) < 2:
            issues.append({"code": "REQUESTER_INVALID", "detail": "Requester label is missing."})
        if not case.get("identity_ok"):
            warnings.append({"code": "IDENTITY_EVIDENCE_NOT_DECLARED", "detail": "Identity evidence is not declared as verified."})
        if not case.get("document_ok"):
            warnings.append({"code": "DOCUMENT_EVIDENCE_NOT_DECLARED", "detail": "Supporting document is not declared as verified."})
        return {
            "ok": not issues,
            "vendor_name": VENDOR_DIRECTORY.get(vendor),
            "issues": issues,
            "warnings": warnings,
            "normalized": {
                "vendor_id": vendor,
                "request_id": (case.get("request_id") or "").strip(),
                "requester": (case.get("requester") or "").strip(),
                "requested_account": (case.get("requested_account") or "").strip().upper(),
            },
        }


class EvidenceAgent:
    name = "evidence_agent"

    def validate(self, case):
        findings = []
        for kind, config in EVIDENCE_KINDS.items():
            declared = bool(case.get(config["column"]))
            ref = (case.get(config["ref_column"]) or "").strip().upper()
            if not declared and not ref:
                status, detail = "MISSING", f"{kind.capitalize()} evidence was not supplied."
            elif declared and not ref:
                status, detail = "ATTESTED", "Recorded attestation accepted for this synthetic demo; no artifact reference supplied."
            elif ref and not declared:
                status, detail = "CONTRADICTION", f"{kind.capitalize()} artifact reference supplied but evidence flag is not declared."
            else:
                match = EVIDENCE_REF_PATTERN.match(ref)
                if not match:
                    status, detail = "INVALID", "Malformed evidence reference."
                elif match.group(1) != config["prefix"]:
                    status, detail = "INVALID", f"Reference prefix does not match {kind} evidence."
                else:
                    vendor_digits = re.sub(r"\D", "", case["vendor_id"])
                    if match.group(2) != vendor_digits:
                        status, detail = "INVALID", "Evidence reference is not bound to this vendor identifier."
                    else:
                        with store.db() as connection:
                            reused = connection.execute(
                                "SELECT case_id FROM evidence_items WHERE kind=? AND ref=? AND case_id<>? LIMIT 1",
                                (kind, ref, case["id"]),
                            ).fetchone()
                        if reused:
                            status, detail = "CONTRADICTION", f"Reference was already validated on another case ({reused['case_id']})."
                        else:
                            status, detail = "VERIFIED", "Evidence reference validated and bound to this vendor."
            findings.append({
                "kind": kind, "ref": ref or None, "declared": declared,
                "status": status, "detail": detail,
                "verified": status in ("ATTESTED", "VERIFIED"),
                "blocking": status in ("MISSING", "INVALID", "CONTRADICTION"),
            })
        return findings


class SourceReconAgent:
    name = "source_recon_agent"

    def __init__(self, vms, pos):
        self.vms = vms
        self.pos = pos

    def reconcile(self, case, simulate_pos_timeout, audit_refs):
        case_id = case["id"]
        vendor = case["vendor_id"]
        out = {
            "vms": {"status": "NOT_RUN", "account": None},
            "pos": {"status": "NOT_RUN", "account": None, "attempts": 0},
            "retries": 0, "recovered": False, "errors": [], "mismatches": [],
            "drift": [],
        }

        # Independent VMS read
        try:
            vms_account = self.vms.read(vendor)
            store.record_tool_call(case_id, "VMS", 1, "SUCCESS")
            audit_refs.append(store.audit(case_id, "VMS_MCP", "VMS_READ", "Independent VMS lookup"))
            out["vms"] = {"status": "SUCCESS", "account": vms_account}
        except Exception as error:  # ToolError or unexpected transport failure
            code = getattr(error, "code", "VMS_TOOL_ERROR")
            store.record_tool_call(case_id, "VMS", 1, "FAILURE")
            audit_refs.append(store.audit(case_id, "ORCHESTRATOR", "VMS_FAILURE", f"{code}: {error}"))
            out["vms"] = {"status": "FAILURE", "account": None, "error": code}
            out["errors"].append({"system": "VMS", "code": code, "message": str(error)})
            return out

        # Independent POS read with bounded retry
        if simulate_pos_timeout:
            self.pos.fail.add(case_id)
        pos_account = None
        for attempt in (1, 2):
            out["pos"]["attempts"] = attempt
            try:
                pos_account = self.pos.read(vendor, case_id)
                store.record_tool_call(case_id, "POS", attempt, "SUCCESS")
                audit_refs.append(store.audit(case_id, "POS_MCP", "POS_READ", "Independent POS lookup"))
                out["pos"] = {"status": "SUCCESS", "account": pos_account, "attempts": attempt}
                out["recovered"] = attempt == 2
                break
            except TimeoutError as error:
                store.record_tool_call(case_id, "POS", attempt, "TIMEOUT")
                audit_refs.append(store.audit(case_id, "POS_MCP", "POS_TIMEOUT", str(error)))
                if attempt == 1:
                    out["retries"] = 1
                    audit_refs.append(store.audit(
                        case_id, "ROOT_AGENT", "BOUNDED_RETRY",
                        f"Retry 1 of {DEFAULT_RETRY_LIMIT} after transient POS timeout",
                    ))
                    continue
                out["pos"] = {"status": "TIMEOUT", "account": None, "attempts": attempt}
                out["errors"].append({
                    "system": "POS", "code": "POS_TIMEOUT_UNRECOVERED",
                    "message": "POS timed out after one bounded retry; case safe-held.",
                })
                return out
            except ToolError as error:
                store.record_tool_call(case_id, "POS", attempt, "FAILURE")
                audit_refs.append(store.audit(case_id, "POS_MCP", "POS_FAILURE", f"{error.code}: {error}"))
                out["pos"] = {"status": "FAILURE", "account": None, "attempts": attempt}
                out["errors"].append({"system": "POS", "code": error.code, "message": error.message})
                return out
            except Exception as error:
                store.record_tool_call(case_id, "POS", attempt, "FAILURE")
                audit_refs.append(store.audit(case_id, "ORCHESTRATOR", "POS_FAILURE", f"POS_TOOL_ERROR: {error}"))
                out["pos"] = {"status": "FAILURE", "account": None, "attempts": attempt}
                out["errors"].append({"system": "POS", "code": "POS_TOOL_ERROR", "message": str(error)})
                return out

        # Reconciliation and drift detection
        vms_account = out["vms"]["account"]
        requested = case["requested_account"]
        if vms_account != pos_account:
            out["mismatches"].append({"code": "VMS_POS_MISMATCH", "detail": f"VMS {vms_account} != POS {pos_account}"})
        if vms_account != requested:
            out["mismatches"].append({"code": "VMS_REQUESTED_MISMATCH", "detail": f"VMS {vms_account} != requested {requested}"})
        if pos_account != requested:
            out["mismatches"].append({"code": "POS_REQUESTED_MISMATCH", "detail": f"POS {pos_account} != requested {requested}"})
        prior_vms, prior_pos = case.get("vms_account"), case.get("pos_account")
        drifted = (
            (prior_vms is not None and prior_vms != vms_account)
            or (prior_pos is not None and prior_pos != pos_account)
        )
        if drifted:
            out["drift"].append({
                "code": "SOURCE_DRIFT_DETECTED",
                "detail": f"Source records changed since last investigation (VMS {prior_vms}->{vms_account}, POS {prior_pos}->{pos_account})",
            })
        return out


class RiskAgent:
    name = "risk_agent"

    def score(self, case, findings, recon):
        mismatch = bool(recon["mismatches"])
        identity_ok = all(item["verified"] for item in findings if item["kind"] == "identity")
        document_ok = all(item["verified"] for item in findings if item["kind"] == "document")
        contradictory = any(item["status"] in ("INVALID", "CONTRADICTION") for item in findings)
        reasons = []
        score = 0
        if mismatch:
            score += 60
            reasons.append("Bank account differs between independent VMS/POS records or the requested account")
        if not identity_ok:
            score += 25
            reasons.append("Requester identity evidence is missing or not verified")
        if not document_ok:
            score += 20
            reasons.append("Supporting document evidence is missing or not verified")
        if contradictory:
            score += 15
            reasons.append("Evidence reference is invalid or contradicts the declared evidence")
        if recon["drift"]:
            reasons.append("Source records drifted since the previous investigation")
        if recon["errors"]:
            reasons.append("A source tool failed; investigation cannot conclude on current facts")
        score = min(100, score)
        level = "HIGH" if score >= 60 else "MEDIUM" if score >= 30 else "LOW"
        return {
            "score": score, "level": level, "reasons": reasons,
            "identity_verified": identity_ok, "document_verified": document_ok,
        }


class PolicyAgent:
    name = "policy_agent"

    def evaluate(self, intake, findings, recon, risk):
        blockers = []
        for issue in intake["issues"]:
            blockers.append({"code": issue["code"], "detail": issue["detail"]})
        for item in findings:
            if item["blocking"]:
                blockers.append({"code": f"EVIDENCE_{item['kind'].upper()}_{item['status']}", "detail": item["detail"]})
        for mismatch in recon["mismatches"]:
            blockers.append({"code": mismatch["code"], "detail": mismatch["detail"]})
        for drift in recon["drift"]:
            blockers.append({"code": drift["code"], "detail": drift["detail"]})
        for error in recon["errors"]:
            blockers.append({"code": error["code"], "detail": error["message"]})
        eligible = not blockers
        status = "AWAITING_APPROVAL" if eligible else "SAFE_HOLD"
        proposal = {
            "action": "apply_mock_vendor_change",
            "case_id": None,
            "vendor_id": None,
            "new_account": None,
            "requires_human_approval": True,
            "consequential": True,
            "synthetic_mock_only": True,
            "permitted": eligible,
        }
        return {
            "status": status, "eligible_for_approval": eligible,
            "blockers": blockers, "proposal": proposal,
        }


class ReportAgent:
    name = "report_agent"

    def compose(self, case, run_id, intake, findings, recon, risk, policy, trace,
                handoffs, memory_hints, audit_refs, recovered):
        return {
            "case_id": case["id"],
            "run_id": run_id,
            "synthetic": True,
            "vendor_id": case["vendor_id"],
            "vendor_name": intake.get("vendor_name"),
            "request_id": case["request_id"],
            "requested_account": case["requested_account"],
            "recommendation": "SAFE_HOLD" if policy["status"] == "SAFE_HOLD" else "AWAITING_HUMAN_DECISION",
            "evidence": findings,
            "sources_checked": [
                {"system": "VMS", "status": recon["vms"]["status"], "account": recon["vms"]["account"]},
                {"system": "POS", "status": recon["pos"]["status"], "account": recon["pos"]["account"],
                 "attempts": recon["pos"]["attempts"]},
            ],
            "source_comparison": {
                "vms_account": recon["vms"]["account"],
                "pos_account": recon["pos"]["account"],
                "requested_account": case["requested_account"],
                "mismatches": recon["mismatches"],
                "source_drift": recon["drift"],
            },
            "risk": risk,
            "policy": policy,
            "tool_failures": recon["errors"],
            "recovery": {"recovered": recovered, "retries": recon["retries"]},
            "subagent_handoffs": handoffs,
            "memory_hints_used": memory_hints,
            "agent_trace_steps": len(trace),
            "audit_event_refs": [seq for seq in audit_refs if seq is not None],
            "approval": {
                "required": policy["eligible_for_approval"],
                "decision": case["decision"],
                "action_state": case["action_state"],
            },
            "limits": [
                "Synthetic VMS/POS records only; no real bank, vendor or payment system is connected.",
                "LLM narration is not applied in this deterministic backend path; reasoning is rule-based and reproducible.",
                "Audit chain is tamper-evident, not immutable against privileged database access.",
            ],
        }


# --------------------------------------------------------------------------
# Root agent orchestration
# --------------------------------------------------------------------------
def run_investigation(case_id, vms, pos, simulate_pos_timeout=False, actor="ROOT_AGENT"):
    case = _case_dict(case_id)
    if not case:
        raise KeyError("Case not found")
    run_id = store.new_id("RUN")
    audit_refs = []
    trace = []
    handoffs = []

    def step(agent, action, status, detail, output=None, error=None):
        entry = {
            "step": len(trace) + 1,
            "agent": agent,
            "action": action,
            "status": status,
            "detail": detail,
            "output": output,
            "error": error,
            "completed_at": store.now(),
        }
        trace.append(entry)
        return entry

    def handoff(to_agent, task, status, output=None):
        record = {
            "from": actor, "to": to_agent, "task": task, "status": status,
            "output_summary": output, "at": store.now(),
        }
        handoffs.append(record)
        audit_refs.append(store.audit(
            case_id, actor, "SUBAGENT_HANDOFF",
            json.dumps({"run_id": run_id, "to": to_agent, "task": task, "status": status}),
        ))
        return record

    plan = [
        {"step": "intake_validation", "agent": "intake_agent"},
        {"step": "evidence_validation", "agent": "evidence_agent"},
        {"step": "source_reconciliation", "agent": "source_recon_agent"},
        {"step": "risk_assessment", "agent": "risk_agent"},
        {"step": "policy_evaluation", "agent": "policy_agent"},
        {"step": "report_generation", "agent": "report_agent"},
    ]

    # Persistent memory recall (hints only; never authoritative)
    lessons = store.recall_memory(case["vendor_id"], limit=5)
    memory_hints = [lesson["lesson"] for lesson in lessons]
    if memory_hints:
        audit_refs.append(store.audit(
            case_id, actor, "MEMORY_RETRIEVED",
            json.dumps({"hints": len(memory_hints), "source": "vendor_lessons"}),
        ))

    events = _load_audit_events(case_id)
    context = build_context(case, lessons, events)
    audit_refs.append(store.audit(case_id, actor, "AGENT_RUN_STARTED",
                                  json.dumps({"run_id": run_id, "plan": [p["step"] for p in plan]})))
    audit_refs.append(store.audit(
        case_id, actor, "CONTEXT_BUILT",
        json.dumps({"estimated_chars": context["estimated_chars"], "compacted": context["compacted"],
                    "events_included": context["audit_summary"]["total_events"]}),
    ))

    intake_agent, evidence_agent = IntakeAgent(), EvidenceAgent()
    recon_agent = SourceReconAgent(vms, pos)
    risk_agent, policy_agent, report_agent = RiskAgent(), PolicyAgent(), ReportAgent()

    intake = None
    findings = []
    recon = None
    risk = None
    policy = None
    recovered = False
    status = "SAFE_HOLD"
    run_error = None

    store.save_run(run_id, case_id, "RUNNING", plan, context, trace, handoffs, {})

    try:
        # 1. Intake sub-agent
        handoff("intake_agent", "Validate intake fields and normalise identifiers", "running")
        intake = intake_agent.run(case)
        step("intake_agent", "intake_validation", "OK" if intake["ok"] else "ISSUES",
             f"Vendor {intake['vendor_name'] or 'unknown'}; {len(intake['issues'])} issue(s), {len(intake['warnings'])} warning(s)",
             output={"issues": [i["code"] for i in intake["issues"]], "warnings": [w["code"] for w in intake["warnings"]]})
        handoffs[-1]["status"] = "completed" if intake["ok"] else "issues"
        audit_refs.append(store.audit(case_id, "INTAKE_AGENT", "INTAKE_VALIDATED",
                                      json.dumps({"ok": intake["ok"], "issues": [i["code"] for i in intake["issues"]]})))

        # 2. Evidence sub-agent
        handoff("evidence_agent", "Validate identity and document evidence claims", "running")
        findings = evidence_agent.validate(case)
        for item in findings:
            store.record_evidence(case_id, item["kind"], item["ref"], item["declared"], item["status"], item["detail"])
        step("evidence_agent", "evidence_validation", "OK" if all(f["verified"] for f in findings) else "BLOCKED",
             "; ".join(f"{f['kind']}={f['status']}" for f in findings),
             output=[{"kind": f["kind"], "status": f["status"], "verified": f["verified"]} for f in findings])
        handoffs[-1]["status"] = "completed" if all(f["verified"] for f in findings) else "blocked"
        audit_refs.append(store.audit(case_id, "EVIDENCE_AGENT", "EVIDENCE_VALIDATED",
                                      json.dumps([{"kind": f["kind"], "status": f["status"]} for f in findings])))

        # 3. Source reconciliation sub-agent (independent VMS/POS tools)
        handoff("source_recon_agent", "Read VMS and POS independently, retry transient POS timeout once", "running")
        recon = recon_agent.reconcile(case, simulate_pos_timeout, audit_refs)
        recovered = recon["recovered"] if not recon["errors"] else (recon["retries"] == 1 and recon["pos"]["status"] == "SUCCESS")
        recon_status = "OK" if not recon["errors"] else "FAILED"
        if recon["mismatches"]:
            recon_status = "MISMATCH"
        step("source_recon_agent", "source_reconciliation", recon_status,
             f"VMS={recon['vms']['status']}, POS={recon['pos']['status']} after {recon['pos']['attempts']} attempt(s); "
             f"{len(recon['mismatches'])} mismatch(es), {len(recon['errors'])} tool error(s)",
             output={"vms": recon["vms"], "pos": recon["pos"], "mismatches": recon["mismatches"], "drift": recon["drift"]},
             error=json.dumps(recon["errors"]) if recon["errors"] else None)
        handoffs[-1]["status"] = recon_status.lower()

        # 4. Risk sub-agent
        handoff("risk_agent", "Compute deterministic risk score from validated facts", "running")
        risk = risk_agent.score(case, findings, recon)
        step("risk_agent", "risk_assessment", "OK",
             f"Score {risk['score']} ({risk['level']}); {len(risk['reasons'])} reason(s)", output=risk)
        handoffs[-1]["status"] = "completed"
        audit_refs.append(store.audit(case_id, "RISK_ENGINE", "RISK_ASSESSED",
                                      json.dumps({"score": risk["score"], "level": risk["level"],
                                                  "identity_verified": risk["identity_verified"],
                                                  "document_verified": risk["document_verified"],
                                                  "mismatch": bool(recon["mismatches"])})))

        # 5. Policy sub-agent
        handoff("policy_agent", "Decide eligibility and approval-gated proposal", "running")
        policy = policy_agent.evaluate(intake, findings, recon, risk)
        policy["proposal"]["case_id"] = case_id
        policy["proposal"]["vendor_id"] = case["vendor_id"]
        policy["proposal"]["new_account"] = case["requested_account"]
        status = policy["status"]
        step("policy_agent", "policy_evaluation", "OK" if policy["eligible_for_approval"] else "SAFE_HOLD",
             f"Status {status}; {len(policy['blockers'])} blocker(s)",
             output={"status": status, "blockers": [b["code"] for b in policy["blockers"]]})
        handoffs[-1]["status"] = "completed" if policy["eligible_for_approval"] else "safe_hold"
        audit_refs.append(store.audit(case_id, "POLICY_ENGINE", "POLICY_EVALUATED",
                                      json.dumps({"status": status, "blockers": [b["code"] for b in policy["blockers"]]})))
        if status == "SAFE_HOLD":
            audit_refs.append(store.audit(case_id, "POLICY_ENGINE", "ACTION_BLOCKED",
                                          "Evidence incomplete, invalid, mismatched or tool failed: " +
                                          ",".join(b["code"] for b in policy["blockers"])))

        # Persist case outcome
        with store.db() as connection:
            connection.execute(
                "UPDATE cases SET vms_account=COALESCE(?,vms_account),pos_account=COALESCE(?,pos_account),"
                "risk_score=?,risk_level=?,status=?,updated_at=? WHERE id=?",
                (recon["vms"]["account"], recon["pos"]["account"], risk["score"], risk["level"], status,
                 store.now(), case_id),
            )
        if status != case["status"]:
            audit_refs.append(store.audit(case_id, actor, "CASE_STATUS_CHANGED",
                                          json.dumps({"from": case["status"], "to": status})))

        case = _case_dict(case_id)

        # 6. Report sub-agent
        handoff("report_agent", "Compose traceable investigation report", "running")
        report = report_agent.compose(
            case, run_id, intake, findings, recon, risk, policy, trace, handoffs,
            memory_hints, audit_refs, recovered,
        )
        step("report_agent", "report_generation", "OK",
             f"Report composed with {len(audit_refs)} audit reference(s)",
             output={"recommendation": report["recommendation"]})
        handoffs[-1]["status"] = "completed"
        audit_refs.append(store.audit(case_id, "REPORT_AGENT", "REPORT_GENERATED",
                                      json.dumps({"run_id": run_id, "recommendation": report["recommendation"]})))
        report["audit_event_refs"] = sorted({seq for seq in audit_refs if seq is not None})
    except Exception as error:  # Recovery: never leave a case silently running
        run_error = f"{type(error).__name__}: {error}"
        status = "SAFE_HOLD"
        step(actor, "run_recovery", "ERROR", "Root agent caught an internal failure and safe-held the case", error=run_error)
        audit_refs.append(store.audit(case_id, actor, "AGENT_RUN_FAILED", run_error))
        with store.db() as connection:
            connection.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?", (store.now(), case_id))
        audit_refs.append(store.audit(case_id, "POLICY_ENGINE", "ACTION_BLOCKED", "Internal agent failure; safe hold"))
        case = _case_dict(case_id)
        report = None

    # Persistent memory lesson
    blocker_codes = [b["code"] for b in (policy["blockers"] if policy else [])]
    failure_codes = [e["code"] for e in (recon["errors"] if recon else [])]
    lesson_parts = [f"{case['vendor_id']}: status={status}"]
    if risk:
        lesson_parts.append(f"risk={risk['level']}({risk['score']})")
    if blocker_codes:
        lesson_parts.append("blockers=" + ",".join(blocker_codes[:4]))
    if failure_codes:
        lesson_parts.append("tool_errors=" + ",".join(failure_codes[:3]))
    if recon and recon["retries"]:
        lesson_parts.append("pos_timeout_recovered" if recovered else "pos_timeout_unrecovered")
    lesson_text = "; ".join(lesson_parts)
    try:
        store.save_memory(
            "vendor", case["vendor_id"], case_id, lesson_text,
            tags=[status] + blocker_codes[:3] + failure_codes[:2],
        )
        audit_refs.append(store.audit(case_id, actor, "MEMORY_SAVED",
                                      json.dumps({"scope": "vendor", "vendor_id": case["vendor_id"]})))
    except Exception as error:  # Memory failure must not corrupt the case outcome
        step(actor, "memory_save", "WARN", f"Memory lesson was not persisted: {error}")

    run_status = "COMPLETED" if status == "AWAITING_APPROVAL" and not run_error else "SAFE_HOLD"
    summary = {
        "case_status": status,
        "recovered": bool(recovered),
        "retries": recon["retries"] if recon else 0,
        "risk": risk,
        "blockers": blocker_codes,
        "tool_errors": recon["errors"] if recon else [],
        "proposal": policy["proposal"] if policy else None,
        "audit_event_refs": sorted({seq for seq in audit_refs if seq is not None}),
        "memory_lesson": lesson_text,
        "insufficient_evidence": bool(blocker_codes),
    }
    if report is not None:
        report["audit_event_refs"] = summary["audit_event_refs"]
    audit_refs.append(store.audit(
        case_id, actor, "AGENT_RUN_COMPLETED",
        json.dumps({"run_id": run_id, "status": run_status, "case_status": status,
                    "recovered": bool(recovered), "retries": summary["retries"]}),
    ))
    summary["audit_event_refs"] = sorted({seq for seq in audit_refs if seq is not None})
    if report is not None:
        report["audit_event_refs"] = summary["audit_event_refs"]
    store.finish_run(run_id, run_status, trace, handoffs, summary, error=run_error)

    fresh = _case_dict(case_id)
    return {
        "case": fresh,
        "recovered": bool(recovered),
        "retries": summary["retries"],
        "run_id": run_id,
        "run_status": run_status,
        "plan": plan,
        "handoffs": handoffs,
        "trace": trace,
        "evidence": findings,
        "risk": risk,
        "policy": policy,
        "tool_errors": summary["tool_errors"],
        "memory_hints_used": memory_hints,
        "memory_lesson": lesson_text,
        "report": report,
        "error": run_error,
    }
