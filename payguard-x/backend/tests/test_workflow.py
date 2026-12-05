import os,tempfile,hashlib
from fastapi.testclient import TestClient
from app import main

def setup_function():
 os.environ["PAYGUARD_REVIEWER_SECRET"]="test-reviewer-secret-1234567890"
 fd,p=tempfile.mkstemp();os.close(fd);main.DB_PATH=p;main.init_db();main.pos.fail.clear()
def cli():return TestClient(main.app,headers={"X-Reviewer-Secret":os.environ["PAYGUARD_REVIEWER_SECRET"]})
def new(c,key,**kw):
 d={"vendor_id":"VND-1001","request_id":"REQ-TEST","requester":"Finance reviewer","requested_account":"ACCT-4812","identity_verified":True,"document_verified":True};d.update(kw)
 return c.post("/cases",json=d,headers={"Idempotency-Key":key})
def investigate(c,key="a"):
 cid=new(c,key).json()["id"]
 assert c.post(f"/cases/{cid}/investigate").json()["case"]["status"]=="AWAITING_APPROVAL"
 return cid
def approve(c,cid,reviewer="Human AP Lead",reason="Verified source evidence"):
 token=c.post(f"/cases/{cid}/approval",json={"reviewer":reviewer,"reason":reason})
 assert token.status_code==200
 return c.post(f"/cases/{cid}/decision",json={"reviewer":reviewer,"reason":reason,"approval_id":token.json()["approval_id"]})

def test_success_requires_single_use_human_approval():
 c=cli();cid=investigate(c)
 assert c.post(f"/cases/{cid}/decision",json={"reviewer":"Human AP Lead","reason":"Verified source evidence"}).status_code==403
 token=c.post(f"/cases/{cid}/approval",json={"reviewer":"Human AP Lead","reason":"Verified source evidence"}).json()["approval_id"]
 r=c.post(f"/cases/{cid}/decision",json={"reviewer":"Human AP Lead","reason":"Verified source evidence","approval_id":token})
 assert r.status_code==200 and r.json()["action_state"]=="MOCK_CHANGE_APPLIED"
 assert c.post(f"/cases/{cid}/decision",json={"reviewer":"Human AP Lead","reason":"Replay attempt","approval_id":token}).status_code==409

def test_missing_evidence_blocks():
 c=cli();cid=new(c,"b",identity_verified=False).json()["id"];assert c.post(f"/cases/{cid}/investigate").json()["case"]["status"]=="SAFE_HOLD"
 assert c.post(f"/cases/{cid}/approval",json={"reviewer":"Human AP Lead","reason":"Proceed now"}).status_code==409

def test_failure_recovery_one_retry():
 c=cli();cid=new(c,"c").json()["id"];r=c.post(f"/cases/{cid}/investigate?simulate_pos_timeout=true").json()
 assert r["recovered"] and r["retries"]==1
 assert [x["outcome"] for x in c.get(f"/cases/{cid}/tools").json() if x["system"]=="POS"]==["TIMEOUT","SUCCESS"]

def test_denial_keeps_state_unchanged():
 c=cli();cid=investigate(c,"d")
 r=c.post(f"/cases/{cid}/approval",json={"reviewer":"Human AP Lead","reason":"DENY: further review required"}).json()
 case=c.get(f"/cases/{cid}").json()
 assert r["decision"]=="DENIED" and case["action_state"]=="UNCHANGED" and case["decision"]=="DENIED"

def test_idempotency():
 c=cli();a=new(c,"same").json()["id"];b=new(c,"same").json()["id"];assert a==b and len(c.get("/cases").json())==1

def test_mismatch_safe_hold():
 c=cli();cid=new(c,"m",requested_account="ACCT-9999").json()["id"];assert c.post(f"/cases/{cid}/investigate").json()["case"]["status"]=="SAFE_HOLD"

def test_audit_hash_chain():
 c=cli();cid=new(c,"audit").json()["id"];c.post(f"/cases/{cid}/investigate");ev=c.get("/audit").json()
 for i,e in enumerate(ev):
  prev="GENESIS" if i==0 else ev[i-1]["event_hash"];p="|".join([str(e["case_id"] or ""),e["actor"],e["event"],e["detail"],e["created_at"],e["previous_hash"]])
  assert e["previous_hash"]==prev and hashlib.sha256(p.encode()).hexdigest()==e["event_hash"]

def test_wrong_case_or_reviewer_cannot_use_approval():
 c=cli();one=investigate(c,"one");two=investigate(c,"two")
 token=c.post(f"/cases/{one}/approval",json={"reviewer":"Human AP Lead","reason":"Reviewed carefully"}).json()["approval_id"]
 assert c.post(f"/cases/{two}/decision",json={"reviewer":"Human AP Lead","reason":"Reviewed carefully","approval_id":token}).status_code==403
 assert c.post(f"/cases/{one}/decision",json={"reviewer":"Different Reviewer","reason":"Reviewed carefully","approval_id":token}).status_code==403

def test_audit_endpoint_reports_valid_chain():
 c=cli();cid=investigate(c,"verify")
 assert c.get("/audit/verify").json()["valid"] is True


def test_trueforge_native_approval_backend_token_path():
 c=cli();cid=investigate(c,"trueforge-allow")
 token=c.post(f"/cases/{cid}/approval",json={"reviewer":"TrueForge human approval","reason":"Reviewer inspected the VMS and POS evidence"}).json()["approval_id"]
 result=c.post(f"/cases/{cid}/decision",json={"reviewer":"TrueForge human approval","reason":"Native TrueForge Allow was observed","approval_id":token})
 assert result.status_code==200
 assert result.json()["decision"]=="APPROVED"
 assert result.json()["action_state"]=="MOCK_CHANGE_APPLIED"

def test_trueforge_native_denial_recording_path():
 c=cli();cid=investigate(c,"trueforge-deny")
 result=c.post(f"/cases/{cid}/approval",json={"reviewer":"TrueForge human approval","reason":"DENY: Native TrueForge tool approval was denied"})
 report=c.get(f"/cases/{cid}/report").json()
 assert result.status_code==200
 assert report["decision"]=="DENIED"
 assert report["action_state"]=="UNCHANGED"
 assert any(e["event"]=="HUMAN_DENIED" for e in report["audit_events"])

def test_reviewer_secret_is_required():
 c=TestClient(main.app)
 cid=investigate(cli(),"secret-check")
 response=c.post(f"/cases/{cid}/approval",json={"reviewer":"Human AP Lead","reason":"Reviewed evidence"})
 assert response.status_code==403
