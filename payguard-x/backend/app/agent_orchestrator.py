"""Deterministic specialist-agent orchestration for PayGuard X.

These agents are real executable Python components, but they are not LLM agents.
TrueForge is an optional, separately configured LLM harness integration.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Callable

@dataclass
class AgentEvent:
    agent: str
    event: str
    status: str
    detail: str
    timestamp: str

class SpecialistAgent:
    name = "specialist"
    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

class IntakeAgent(SpecialistAgent):
    name = "intake_agent"
    def run(self, context):
        case = context["case"]
        return {"case_id": case["id"], "vendor_id": case["vendor_id"],
                "request_id": case["request_id"], "intake_valid": True}

class EvidenceAgent(SpecialistAgent):
    name = "evidence_agent"
    def run(self, context):
        case = context["case"]
        checks = {"identity_verified": bool(case["identity_ok"]),
                  "document_verified": bool(case["document_ok"])}
        return {"checks": checks, "complete": all(checks.values())}

class ReconciliationAgent(SpecialistAgent):
    name = "reconciliation_agent"
    def run(self, context):
        vms_account = context["vms_account"]
        pos_account = context["pos_account"]
        requested = context["case"]["requested_account"]
        return {"vms_matches_pos": vms_account == pos_account,
                "pos_matches_requested": pos_account == requested,
                "mismatch": not (vms_account == pos_account == requested)}

class RiskAgent(SpecialistAgent):
    name = "risk_agent"
    def run(self, context):
        rec = context["reconciliation"]
        evidence = context["evidence"]
        score = (55 if rec["mismatch"] else 0)
        score += 25 if not evidence["checks"]["identity_verified"] else 0
        score += 20 if not evidence["checks"]["document_verified"] else 0
        level = "HIGH" if score >= 60 else "MEDIUM" if score >= 30 else "LOW"
        return {"score": score, "level": level,
                "reasons": (["Source account mismatch"] if rec["mismatch"] else [])
                    + (["Identity evidence missing"] if not evidence["checks"]["identity_verified"] else [])
                    + (["Supporting document missing"] if not evidence["checks"]["document_verified"] else [])}

class ReportAgent(SpecialistAgent):
    name = "report_agent"
    def run(self, context):
        return {"summary": "Investigation completed; human review remains mandatory for any consequential action.",
                "risk": context["risk"], "evidence": context["evidence"],
                "reconciliation": context["reconciliation"]}

class RootCoordinator:
    """Runs explicit specialist stages and emits an auditable execution trace."""
    def __init__(self, audit: Callable, vms_read: Callable, pos_read: Callable):
        self.audit, self.vms_read, self.pos_read = audit, vms_read, pos_read
        self.intake, self.evidence = IntakeAgent(), EvidenceAgent()
        self.reconcile, self.risk, self.report = ReconciliationAgent(), RiskAgent(), ReportAgent()

    def _record(self, case_id, agent, event, detail, status="SUCCESS"):
        self.audit(case_id, agent.upper(), event, detail)
        return AgentEvent(agent, event, status, detail,
                          datetime.now(timezone.utc).isoformat())

    def run(self, case: dict, simulate_pos_timeout: bool = False):
        cid = case["id"]
        events = [self._record(cid, "root_coordinator", "PLAN_CREATED",
                               "Delegated intake, evidence, reconciliation, risk and reporting stages")]
        context = {"case": case}
        context["intake"] = self.intake.run(context)
        events.append(self._record(cid, self.intake.name, "INTAKE_VALIDATED",
                                   "Structured request and vendor identifiers validated"))
        context["evidence"] = self.evidence.run(context)
        events.append(self._record(cid, self.evidence.name, "EVIDENCE_REVIEWED",
                                   "Identity and document evidence evaluated independently"))
        try:
            context["vms_account"] = self.vms_read(case["vendor_id"])
            events.append(self._record(cid, "vms_read_agent", "VMS_READ",
                                       "Retrieved independent vendor-master record"))
            context["pos_account"] = self.pos_read(case["vendor_id"], cid, simulate_pos_timeout)
            events.append(self._record(cid, "pos_read_agent", "POS_READ",
                                       "Retrieved independent payment-operations record"))
        except TimeoutError as exc:
            events.append(self._record(cid, "pos_read_agent", "POS_TIMEOUT", str(exc), "RETRYABLE"))
            raise
        context["reconciliation"] = self.reconcile.run(context)
        events.append(self._record(cid, self.reconcile.name, "SOURCES_RECONCILED",
                                   "Compared VMS, POS and requested account values"))
        context["risk"] = self.risk.run(context)
        events.append(self._record(cid, self.risk.name, "RISK_ASSESSED",
                                   f"Deterministic score {context['risk']['score']} ({context['risk']['level']})"))
        context["report"] = self.report.run(context)
        events.append(self._record(cid, self.report.name, "REPORT_CREATED",
                                   "Structured findings prepared; no consequential action executed"))
        events.append(self._record(cid, "root_coordinator", "WORKFLOW_COMPLETED",
                                   "Specialist results consolidated; human approval gate remains active"))
        return {"events": [asdict(e) for e in events], "results": context}
