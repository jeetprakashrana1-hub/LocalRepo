import os, sqlite3, uuid, json, hashlib, hmac
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional

DB_PATH=os.getenv("PAYGUARD_DB",str(Path(__file__).resolve().parents[1]/"payguard.sqlite3"))
app=FastAPI(title="PayGuard X API",version="0.3.0")
# Local demo only. Do not expose this unauthenticated synthetic API to the public internet.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
def now(): return datetime.now(timezone.utc).isoformat()
def require_reviewer_secret(secret: Optional[str]):
 expected=os.getenv("PAYGUARD_REVIEWER_SECRET","")
 if len(expected)<24: raise HTTPException(503,"Reviewer secret is not configured; approval is disabled")
 if not secret or not hmac.compare_digest(secret,expected): raise HTTPException(403,"Reviewer authentication failed")
def db():
 c=sqlite3.connect(DB_PATH,timeout=10); c.row_factory=sqlite3.Row; return c
def init_db():
 with db() as c:
  c.executescript("""CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,vendor_id TEXT,request_id TEXT,requester TEXT,requested_account TEXT,status TEXT,risk_score INTEGER,risk_level TEXT,identity_ok INTEGER,document_ok INTEGER,vms_account TEXT,pos_account TEXT,action_state TEXT,decision TEXT,created_at TEXT,updated_at TEXT,idempotency_key TEXT UNIQUE);
  CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,actor TEXT,event TEXT,detail TEXT,created_at TEXT,previous_hash TEXT,event_hash TEXT);
  CREATE TABLE IF NOT EXISTS tool_calls(id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,system TEXT,attempt INTEGER,outcome TEXT,created_at TEXT);\n  CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY,case_id TEXT NOT NULL,reviewer TEXT NOT NULL,reason TEXT NOT NULL,used INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL);""")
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
 reviewer:str=Field(min_length=2); reason:str=Field(min_length=5); approval_id:Optional[str]=None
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
@app.post("/cases/{cid}/approval")
def issue_human_approval(cid: str, x: Review, reviewer_secret: Optional[str]=Header(None,alias="X-Reviewer-Secret")):
 require_reviewer_secret(reviewer_secret)
 c=get_case(cid)
 if c["status"]!="AWAITING_APPROVAL" or c["decision"]!="PENDING":
  raise HTTPException(409,"Case is not eligible for approval")
 if x.reviewer.lower().startswith("system"):
  raise HTTPException(422,"Human reviewer required")
 if x.reason.strip().lower().startswith("deny:"):
  with db() as d:
   d.execute("UPDATE cases SET decision='DENIED',status='BLOCKED',action_state='UNCHANGED',updated_at=? WHERE id=?",(now(),cid))
  audit(cid,x.reviewer,"HUMAN_DENIED",x.reason)
  audit(cid,"MOCK_ACTION","NOT_EXECUTED","Denied; state unchanged")
  return {"decision":"DENIED","action_state":"UNCHANGED"}
 if vms.read(c["vendor_id"])!=pos.read(c["vendor_id"],cid) or vms.read(c["vendor_id"])!=c["vms_account"] or pos.read(c["vendor_id"],cid)!=c["pos_account"]:
  with db() as d:d.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?",(now(),cid))
  audit(cid,"POLICY_ENGINE","PRE_APPROVAL_CHECK_FAILED","Source records changed")
  raise HTTPException(409,"Source changed; safe hold")
 approval_id=uuid.uuid4().hex
 with db() as d:
  d.execute("INSERT INTO approvals(id,case_id,reviewer,reason,used,created_at) VALUES(?,?,?,?,0,?)",(approval_id,cid,x.reviewer,x.reason,now()))
 audit(cid,x.reviewer,"HUMAN_APPROVAL_TOKEN_ISSUED","One-time approval bound to this case and reviewer")
 return {"approval_id":approval_id,"case_id":cid,"reviewer":x.reviewer,"scope":"single synthetic mock action","single_use":True}

@app.post("/cases/{cid}/decision")
def decision(cid:str,x:Review,reviewer_secret:Optional[str]=Header(None,alias="X-Reviewer-Secret")):
 require_reviewer_secret(reviewer_secret)
 c=get_case(cid)
 if c["status"]!="AWAITING_APPROVAL" or c["decision"]!="PENDING":raise HTTPException(409,"Not eligible for human approval")
 if x.reviewer.lower().startswith("system"):raise HTTPException(422,"Human reviewer required")
 if x.reason.strip().lower().startswith("deny:"):
  with db() as d:d.execute("UPDATE cases SET decision='DENIED',status='BLOCKED',action_state='UNCHANGED',updated_at=? WHERE id=?",(now(),cid))
  audit(cid,x.reviewer,"HUMAN_DENIED",x.reason); audit(cid,"MOCK_ACTION","NOT_EXECUTED","Denied; state unchanged")
  return get_case(cid)
 if not x.approval_id: raise HTTPException(403,"A one-time human approval reference is required")
 with db() as d:
  approval=d.execute("SELECT * FROM approvals WHERE id=? AND case_id=? AND reviewer=? AND used=0",(x.approval_id,cid,x.reviewer)).fetchone()
  if not approval: raise HTTPException(403,"Approval reference invalid, mismatched, or already used")
  d.execute("UPDATE approvals SET used=1 WHERE id=? AND used=0",(x.approval_id,))
 if vms.read(c["vendor_id"])!=pos.read(c["vendor_id"],cid) or vms.read(c["vendor_id"])!=c["vms_account"] or pos.read(c["vendor_id"],cid)!=c["pos_account"]:
  with db() as d:d.execute("UPDATE cases SET status='SAFE_HOLD',updated_at=? WHERE id=?",(now(),cid))
  audit(cid,"POLICY_ENGINE","PRE_ACTION_CHECK_FAILED","Source records changed"); raise HTTPException(409,"Source changed; safe hold")
 with db() as d:
  d.execute("UPDATE cases SET decision='APPROVED',status='COMPLETED',action_state='MOCK_CHANGE_APPLIED',updated_at=? WHERE id=?",(now(),cid))
 audit(cid,x.reviewer,"HUMAN_APPROVED",x.reason)
 audit(cid,"MOCK_ACTION","EXECUTED","Synthetic mock action only; one-time approval reference consumed")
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


@app.get("/cases/{cid}/report")
def case_report(cid: str):
 x=get_case(cid)
 with db() as c:
  events=[dict(r) for r in c.execute("SELECT seq,actor,event,detail,created_at,event_hash FROM audit WHERE case_id=? ORDER BY seq",(cid,))]
 return {
  "case_id":x["id"],"vendor_id":x["vendor_id"],"request_id":x["request_id"],
  "status":x["status"],"risk_score":x["risk_score"],"risk_level":x["risk_level"],
  "evidence":{"identity_verified":bool(x["identity_ok"]),"document_verified":bool(x["document_ok"])},
  "source_records":{"vms_account":x["vms_account"],"pos_account":x["pos_account"]},
  "decision":x["decision"],"action_state":x["action_state"],
  "recommendation":"SAFE_HOLD" if x["status"]=="SAFE_HOLD" else ("APPROVED_MOCK_ACTION" if x["decision"]=="APPROVED" else "AWAITING_HUMAN_DECISION" if x["decision"]=="PENDING" else "DENIED"),
  "audit_event_count":len(events),"audit_events":events
 }

@app.get("/audit/verify")
def verify_audit():
 with db() as c: events=[dict(r) for r in c.execute("SELECT * FROM audit ORDER BY seq")]
 previous="GENESIS"
 for event in events:
  payload="|".join([str(event["case_id"] or ""),event["actor"],event["event"],event["detail"],event["created_at"],event["previous_hash"]])
  expected=hashlib.sha256(payload.encode()).hexdigest()
  if event["previous_hash"]!=previous or event["event_hash"]!=expected:
   return {"valid":False,"broken_at_sequence":event["seq"],"events_checked":event["seq"]}
  previous=event["event_hash"]
 return {"valid":True,"events_checked":len(events),"head_hash":previous}
