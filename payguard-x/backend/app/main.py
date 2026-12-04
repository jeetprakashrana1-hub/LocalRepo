import os, sqlite3, uuid, json, hashlib
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel, Field
from typing import Optional

DB_PATH=os.getenv("PAYGUARD_DB",str(Path(__file__).resolve().parents[1]/"payguard.sqlite3"))
app=FastAPI(title="PayGuard X API",version="0.2.0")
def now(): return datetime.now(timezone.utc).isoformat()
def db():
 c=sqlite3.connect(DB_PATH,timeout=10); c.row_factory=sqlite3.Row; return c
def init_db():
 with db() as c:
  c.executescript("""CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,vendor_id TEXT,request_id TEXT,requester TEXT,requested_account TEXT,status TEXT,risk_score INTEGER,risk_level TEXT,identity_ok INTEGER,document_ok INTEGER,vms_account TEXT,pos_account TEXT,action_state TEXT,decision TEXT,created_at TEXT,updated_at TEXT,idempotency_key TEXT UNIQUE);
  CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,actor TEXT,event TEXT,detail TEXT,created_at TEXT,previous_hash TEXT,event_hash TEXT);
  CREATE TABLE IF NOT EXISTS tool_calls(id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,system TEXT,attempt INTEGER,outcome TEXT,created_at TEXT);""")
init_db()
def audit(cid,actor,event,detail):
 with db() as c:
  r=c.execute("SELECT event_hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone(); prev=r["event_hash"] if r else "GENESIS"; ts=now()
  payload="|".join([str(cid or ""),actor,event,detail,ts,prev]); h=hashlib.sha256(payload.encode()).hexdigest()
  c.execute("INSERT INTO audit(case_id,actor,event,detail,created_at,previous_hash,event_hash) VALUES(?,?,?,?,?,?,?)",(cid,actor,event,detail,ts,prev,h))
def get_case(cid):
 with db() as c:r=c.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
 if not r: raise HTTPException(404,"Case not found")
 return dict(r)
class Intake(BaseModel):
 vendor_id:str=Field(min_length=3); request_id:str=Field(min_length=3); requester:str=Field(min_length=2)
 requested_account:str=Field(min_length=4); identity_verified:bool=False; document_verified:bool=False
class Review(BaseModel):
 reviewer:str=Field(min_length=2); reason:str=Field(min_length=5)
class VMS:
 records={"VND-1001":"ACCT-4812","VND-1002":"ACCT-9920","VND-1003":"ACCT-1138"}
 def read(self,v):
  if v not in self.records: raise KeyError("VMS record missing")
  return self.records[v]
class POS:
 records={"VND-1001":"ACCT-4812","VND-1002":"ACCT-4812","VND-1003":"ACCT-1138"}
 def __init__(self): self.fail=set()
 def read(self,v,cid):
  if cid in self.fail: self.fail.remove(cid); raise TimeoutError("Synthetic POS timeout")
  if v not in self.records: raise KeyError("POS record missing")
  return self.records[v]
vms=VMS(); pos=POS()
@app.get("/health")
def health(): return {"status":"ok","mode":"synthetic-demo"}
@app.post("/cases",status_code=201)
def create(x:Intake,idempotency_key:Optional[str]=Header(None,alias="Idempotency-Key")):
 if not idempotency_key: raise HTTPException(400,"Idempotency-Key required")
 with db() as c:
  old=c.execute("SELECT id FROM cases WHERE idempotency_key=?",(idempotency_key,)).fetchone()
  if old:return get_case(old["id"])
  cid="PGX-"+uuid.uuid4().hex[:10].upper(); ts=now()
  c.execute("INSERT INTO cases VALUES(?,?,?,?,?,'RECEIVED',NULL,NULL,?,?,NULL,NULL,'UNCHANGED','PENDING',?,?,?)",(cid,x.vendor_id,x.request_id,x.requester,x.requested_account,int(x.identity_verified),int(x.document_verified),ts,ts,idempotency_key))
 audit(cid,"API","CASE_CREATED","Synthetic request"); return get_case(cid)
@app.post("/cases/{cid}/investigate")
def investigate(cid:str,simulate_pos_timeout:bool=False):
 x=get_case(cid)
 if x["status"]!="RECEIVED": raise HTTPException(409,"Case not eligible")
 try:
  va=vms.read(x["vendor_id"])
  with db() as c:c.execute("INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",(cid,"VMS",1,"SUCCESS",now()))
  audit(cid,"VMS_MCP","VMS_READ","Independent VMS lookup")
 except Exception as e: audit(cid,"ORCHESTRATOR","VMS_FAILURE",str(e)); raise HTTPException(502,"VMS failure; safe hold")
 if simulate_pos_timeout:pos.fail.add(cid)
 pa=None
 for attempt in (1,2):
  try:
   pa=pos.read(x["vendor_id"],cid)
   with db() as c:c.execute("INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",(cid,"POS",attempt,"SUCCESS",now()))
   audit(cid,"POS_MCP","POS_READ","Independent POS lookup"); break
  except TimeoutError as e:
   with db() as c:c.execute("INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",(cid,"POS",attempt,"TIMEOUT",now()))
   audit(cid,"POS_MCP","POS_TIMEOUT",str(e))
   if attempt==2:
    with db() as c:c.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?",(now(),cid))
    return {"case":get_case(cid),"recovered":False,"retries":1}
 mismatch=(va!=pa or pa!=x["requested_account"]); identity=bool(x["identity_ok"]); document=bool(x["document_ok"])
 score=(55 if mismatch else 0)+(25 if not identity else 0)+(20 if not document else 0)
 level="HIGH" if score>=60 else "MEDIUM" if score>=30 else "LOW"
 status="AWAITING_APPROVAL" if identity and document and not mismatch else "SAFE_HOLD"
 with db() as c:c.execute("UPDATE cases SET vms_account=?,pos_account=?,risk_score=?,risk_level=?,status=?,updated_at=? WHERE id=?",(va,pa,score,level,status,now(),cid))
 audit(cid,"RISK_ENGINE","RISK_ASSESSED",json.dumps({"score":score,"level":level,"mismatch":mismatch}))
 if status=="SAFE_HOLD":audit(cid,"POLICY_ENGINE","ACTION_BLOCKED","Evidence incomplete or account mismatch")
 return {"case":get_case(cid),"recovered":True,"retries":1 if simulate_pos_timeout else 0}
@app.post("/cases/{cid}/decision")
def decision(cid:str,x:Review):
 if x.reviewer.lower().startswith("system"):
  raise HTTPException(422,"Human reviewer required")
 mismatch = False
 denied = x.reason.strip().lower().startswith("deny:")
 with db() as d:
  d.execute("BEGIN IMMEDIATE")
  row=d.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
  if not row:
   raise HTTPException(404,"Case not found")
  c=dict(row)
  if c["status"]!="AWAITING_APPROVAL" or c["decision"]!="PENDING":
   raise HTTPException(409,"Not eligible for human approval")
  # Re-check all three values while holding the SQLite write lock.
  current_vms=vms.read(c["vendor_id"])
  current_pos=pos.read(c["vendor_id"],cid)
  if not (current_vms==current_pos==c["requested_account"]):
   d.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?",(now(),cid))
   mismatch=True
  elif denied:
   changed=d.execute("UPDATE cases SET decision='DENIED',status='BLOCKED',action_state='UNCHANGED',updated_at=? WHERE id=? AND decision='PENDING' AND status='AWAITING_APPROVAL'",(now(),cid)).rowcount
   if changed!=1: raise HTTPException(409,"Decision already recorded")
  else:
   changed=d.execute("UPDATE cases SET decision='APPROVED',status='COMPLETED',action_state='MOCK_CHANGE_APPLIED',updated_at=? WHERE id=? AND decision='PENDING' AND status='AWAITING_APPROVAL'",(now(),cid)).rowcount
   if changed!=1: raise HTTPException(409,"Decision already recorded")
 if mismatch:
  audit(cid,"POLICY_ENGINE","PRE_ACTION_CHECK_FAILED","VMS, POS and requested account must all match")
  raise HTTPException(409,"Source changed or requested account mismatch; safe hold")
 if denied:
  audit(cid,x.reviewer,"HUMAN_DENIED",x.reason)
  audit(cid,"MOCK_ACTION","NOT_EXECUTED","Denied; state unchanged")
 else:
  audit(cid,x.reviewer,"HUMAN_APPROVED",x.reason)
  audit(cid,"MOCK_ACTION","EXECUTED","Synthetic mock action only")
 return get_case(cid)
@app.get("/cases")
def list_cases():
 with db() as c:return [dict(r) for r in c.execute("SELECT * FROM cases ORDER BY created_at DESC")]
@app.get("/cases/{cid}")
def read_case(cid:str):return get_case(cid)
@app.get("/cases/{cid}/tools")
def tool_history(cid:str):
 get_case(cid)
 with db() as c:return [dict(r) for r in c.execute("SELECT * FROM tool_calls WHERE case_id=? ORDER BY id",(cid,))]
@app.get("/audit")
def audit_history():
 with db() as c:return [dict(r) for r in c.execute("SELECT * FROM audit ORDER BY seq")]


# --- Full-stack agent orchestration and dashboard integration ---
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from .agent_orchestrator import RootCoordinator
from . import trueforge_bridge

def _agent_pos_read(vendor_id: str, case_id: str, simulate_timeout: bool):
    if simulate_timeout:
        pos.fail.add(case_id)
    for attempt in (1, 2):
        try:
            value = pos.read(vendor_id, case_id)
            with db() as c:
                c.execute("INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",
                          (case_id, "POS", attempt, "SUCCESS", now()))
            return value
        except TimeoutError as exc:
            with db() as c:
                c.execute("INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",
                          (case_id, "POS", attempt, "TIMEOUT", now()))
            audit(case_id, "POS_MCP", "POS_TIMEOUT", str(exc))
            if attempt == 2:
                with db() as c:
                    c.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?",
                              (now(), case_id))
                raise

@app.get("/agent/status")
def agent_status():
    return {
        "local_orchestrator": {"available": True, "mode": "deterministic-specialist-agents"},
        "trueforge": trueforge_bridge.status(),
        "dashboard": {"available": True, "path": "/ui/"},
    }

@app.post("/agent/run/{cid}")
def run_agent_workflow(cid: str, simulate_pos_timeout: bool = False):
    case = get_case(cid)
    if case["status"] != "RECEIVED":
        raise HTTPException(409, "Case is not eligible for a new agent investigation")
    try:
        coordinator = RootCoordinator(
            audit=audit,
            vms_read=lambda vendor_id: vms.read(vendor_id),
            pos_read=lambda vendor_id, case_id, simulate: _agent_pos_read(
                vendor_id, case_id, simulate_pos_timeout
            ),
        )
        result = coordinator.run(case, simulate_pos_timeout=simulate_pos_timeout)
    except TimeoutError:
        return {"case": get_case(cid), "status": "SAFE_HOLD",
                "recovered": False, "reason": "POS failed after one bounded retry"}
    values = result["results"]
    risk = values["risk"]
    mismatch = values["reconciliation"]["mismatch"]
    evidence_complete = values["evidence"]["complete"]
    status = "AWAITING_APPROVAL" if evidence_complete and not mismatch else "SAFE_HOLD"
    with db() as c:
        c.execute(
            "UPDATE cases SET vms_account=?,pos_account=?,risk_score=?,risk_level=?,status=?,updated_at=? WHERE id=?",
            (values["vms_account"], values["pos_account"], risk["score"],
             risk["level"], status, now(), cid)
        )
        c.execute("INSERT INTO tool_calls(case_id,system,attempt,outcome,created_at) VALUES(?,?,?,?,?)",
                  (cid, "VMS", 1, "SUCCESS", now()))
    audit(cid, "POLICY_ENGINE", "ACTION_BLOCKED" if status == "SAFE_HOLD" else "APPROVAL_REQUIRED",
          "Evidence incomplete or source mismatch" if status == "SAFE_HOLD"
          else "Findings ready; waiting for explicit human decision")
    return {"case": get_case(cid), "orchestration": result,
            "human_approval_required": status == "AWAITING_APPROVAL",
            "action_executed": False}

@app.post("/agent/trueforge/{cid}")
def run_trueforge_advisory(cid: str):
    case = get_case(cid)
    prompt = (
        "You are the PayGuard X investigation assistant. Analyze this synthetic case. "
        "Use only configured read-only tools. Do not update vendor/payment records, "
        "do not approve actions, and do not claim a human approved anything. "
        "Return evidence gaps, discrepancies, risk considerations and a concise report. "
        "A separate human approval gate controls any mock consequential action.\n"
        + json.dumps({k: case.get(k) for k in (
            "id", "vendor_id", "request_id", "requested_account", "identity_ok",
            "document_ok", "vms_account", "pos_account", "risk_score", "risk_level", "status"
        )}, sort_keys=True)
    )
    try:
        result = trueforge_bridge.run_advisory_turn(prompt)
        audit(cid, "TRUEFORGE_RUNTIME", "TRUEFORGE_TURN_FINISHED",
              f"TrueForge advisory turn status: {result.get('status')}")
        return result
    except Exception as exc:
        audit(cid, "TRUEFORGE_RUNTIME", "TRUEFORGE_UNAVAILABLE", str(exc)[:300])
        raise HTTPException(503, f"TrueForge is not ready: {str(exc)}")

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="payguard-ui")

@app.get("/", include_in_schema=False)
def dashboard_home():
    return RedirectResponse(url="/ui/")
