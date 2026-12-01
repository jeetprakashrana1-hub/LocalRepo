import os,tempfile,hashlib
from fastapi.testclient import TestClient
from app import main
def setup_function():
 fd,p=tempfile.mkstemp();os.close(fd);main.DB_PATH=p;main.init_db();main.pos.fail.clear()
def cli():return TestClient(main.app)
def new(c,key,**kw):
 d={"vendor_id":"VND-1001","request_id":"REQ-TEST","requester":"Finance reviewer","requested_account":"ACCT-4812","identity_verified":True,"document_verified":True};d.update(kw)
 return c.post("/cases",json=d,headers={"Idempotency-Key":key})
def test_success_and_explicit_approval():
 c=cli();cid=new(c,"a").json()["id"];assert c.post(f"/cases/{cid}/investigate").json()["case"]["status"]=="AWAITING_APPROVAL"
 r=c.post(f"/cases/{cid}/decision",json={"reviewer":"Human AP Lead","reason":"Verified source evidence"});assert r.json()["action_state"]=="MOCK_CHANGE_APPLIED"
def test_missing_evidence_blocks():
 c=cli();cid=new(c,"b",identity_verified=False).json()["id"];assert c.post(f"/cases/{cid}/investigate").json()["case"]["status"]=="SAFE_HOLD"
 assert c.post(f"/cases/{cid}/decision",json={"reviewer":"Human AP Lead","reason":"Proceed now"}).status_code==409
def test_failure_recovery_one_retry():
 c=cli();cid=new(c,"c").json()["id"];r=c.post(f"/cases/{cid}/investigate?simulate_pos_timeout=true").json()
 assert r["recovered"] and r["retries"]==1
 assert [x["outcome"] for x in c.get(f"/cases/{cid}/tools").json() if x["system"]=="POS"]==["TIMEOUT","SUCCESS"]
def test_denial_keeps_state_unchanged():
 c=cli();cid=new(c,"d").json()["id"];c.post(f"/cases/{cid}/investigate")
 r=c.post(f"/cases/{cid}/decision",json={"reviewer":"Human AP Lead","reason":"DENY: further review required"}).json()
 assert r["decision"]=="DENIED" and r["action_state"]=="UNCHANGED"
def test_idempotency():
 c=cli();a=new(c,"same").json()["id"];b=new(c,"same").json()["id"];assert a==b and len(c.get("/cases").json())==1
def test_mismatch_safe_hold():
 c=cli();cid=new(c,"m",requested_account="ACCT-9999").json()["id"];assert c.post(f"/cases/{cid}/investigate").json()["case"]["status"]=="SAFE_HOLD"
def test_audit_hash_chain():
 c=cli();cid=new(c,"audit").json()["id"];c.post(f"/cases/{cid}/investigate");ev=c.get("/audit").json()
 for i,e in enumerate(ev):
  prev="GENESIS" if i==0 else ev[i-1]["event_hash"];p="|".join([str(e["case_id"] or ""),e["actor"],e["event"],e["detail"],e["created_at"],e["previous_hash"]])
  assert e["previous_hash"]==prev and hashlib.sha256(p.encode()).hexdigest()==e["event_hash"]
