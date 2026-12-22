(() => {
  const $ = (id) => document.getElementById(id);
  let currentCase = null;
  const FALLBACK_URL = "http://127.0.0.1:8000";
  function defaultBase() {
    try {
      const saved = localStorage.getItem("payguardx_api_url");
      if (saved && saved.trim()) return saved.trim();
    } catch {}
    // When served by the FastAPI backend, the API is same-origin.
    if (location.protocol.startsWith("http") && !/github\.io$/i.test(location.hostname)) return location.origin;
    return FALLBACK_URL;
  }
  const fieldStyle = "display:block;width:100%;margin-top:5px;padding:9px;background:#0b1423;color:#e8eef8;border:1px solid #263750;border-radius:8px";
  const panel = `
  <div class="card" id="pgxBackendPanel" style="margin:14px 0;border:1px solid #53d6d066">
    <div class="row" style="align-items:center;gap:12px;flex-wrap:wrap">
      <div><div class="eyebrow">LIVE AGENT WORKFLOW</div><h3 style="margin:3px 0">Root agent + sub-agents · VMS/POS tools · memory · audit</h3><p class="tiny muted">This panel calls the FastAPI + SQLite service (synthetic data only). The existing scenario lab remains a separate browser-only simulation.</p></div>
      <span class="tag amber" id="pgxApiStatus">NOT CONNECTED</span>
    </div>
    <div class="grid" style="grid-template-columns:2fr 1fr;gap:10px;margin-top:12px">
      <label class="tiny muted">API base URL<input id="pgxApiBase" style="${fieldStyle}" value="${defaultBase()}"></label>
      <div style="display:flex;align-items:end"><button id="pgxConnect" class="primary" style="width:100%">Connect / check health</button></div>
    </div>
    <label class="tiny muted">Reviewer secret<input id="pgxReviewerSecret" type="password" placeholder="Enter the PAYGUARD_REVIEWER_SECRET configured for the API" style="${fieldStyle}" autocomplete="off"></label>
    <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-top:10px">
      <label class="tiny muted">Vendor ID<input id="pgxVendor" value="VND-1001" style="${fieldStyle}"></label>
      <label class="tiny muted">Request ID<input id="pgxRequest" value="REQ-LIVE-001" style="${fieldStyle}"></label>
      <label class="tiny muted">Requested account<input id="pgxAccount" value="ACCT-4812" style="${fieldStyle}"></label>
      <label class="tiny muted">Requester<input id="pgxRequester" value="Finance Operations Reviewer" style="${fieldStyle}"></label>
    </div>
    <div class="row" style="gap:18px;flex-wrap:wrap;margin:10px 0">
      <label class="tiny"><input type="checkbox" id="pgxIdentity" checked> Identity evidence verified</label>
      <label class="tiny"><input type="checkbox" id="pgxDocument" checked> Supporting document verified</label>
      <label class="tiny"><input type="checkbox" id="pgxTimeout"> Inject one POS timeout</label>
    </div>
    <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">
      <label class="tiny muted">Identity ref (optional, e.g. IDV-1001-AB12)<input id="pgxIdentityRef" placeholder="Leave empty = attested" style="${fieldStyle}"></label>
      <label class="tiny muted">Document ref (optional, e.g. DOC-1001-CD34)<input id="pgxDocumentRef" placeholder="Leave empty = attested" style="${fieldStyle}"></label>
    </div>
    <div class="actions"><button id="pgxRun" class="primary">Create case + run root agent</button><button id="pgxRefresh">Refresh case</button></div>
    <div class="row" style="gap:8px;flex-wrap:wrap;margin-top:10px">
      <button id="pgxTrace" class="ghost">Show agent trace</button>
      <button id="pgxReport" class="ghost">Show report</button>
      <button id="pgxEvidence" class="ghost">Show evidence</button>
      <button id="pgxToolHistory" class="ghost">Show tool calls</button>
      <button id="pgxAudit" class="ghost">Verify audit chain</button>
      <button id="pgxMemory" class="ghost">Show memory</button>
      <button id="pgxAgents" class="ghost">Show agents</button>
    </div>
    <div id="pgxDecisionArea" style="display:none;margin-top:12px;padding:12px;border:1px solid #263750;border-radius:10px">
      <div class="tiny muted">HUMAN APPROVAL GATE — consequential action is mock-only</div>
      <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:8px 0">
        <input id="pgxReviewer" value="Human AP Lead" aria-label="Reviewer" style="${fieldStyle}">
        <input id="pgxReason" value="Reviewed evidence and authorize this synthetic test" aria-label="Decision reason" style="${fieldStyle}">
      </div>
      <div class="actions"><button id="pgxApprove" class="good">Approve directly in dashboard</button><button id="pgxDeny" class="danger">Deny action</button></div>
      <div class="actions" style="margin-top:8px"><button id="pgxPrepareTF" class="primary">Prepare token for TrueForge approval</button><button id="pgxRecordTFDeny" class="danger">Record TrueForge denial</button></div>
      <pre id="pgxTfToken" style="white-space:pre-wrap;overflow-wrap:anywhere;background:#111d30;padding:10px;border-radius:8px;margin-top:8px;color:#9ee7d5;display:none"></pre>
      <p class="tiny muted">TrueForge path: prepare this one-time case-bound token, copy it into the agent conversation, then invoke apply_mock_vendor_change. TrueForge must show its native Allow/Deny pause. If denied, return here and record the denial. The dashboard direct-approval button is a separate demo path.</p>
    </div>
    <pre id="pgxResult" style="white-space:pre-wrap;overflow-wrap:anywhere;background:#0b1423;padding:12px;border-radius:8px;margin-top:12px;max-height:300px;overflow:auto;color:#cbd8e8">Connect to the API to start a persisted workflow.</pre>
  </div>`;
  function base(){return ($("pgxApiBase")?.value || defaultBase()).trim().replace(/\/$/,"");}
  async function api(path, options={}) {
    const response = await fetch(base()+path, { ...options, headers: { "Content-Type":"application/json", ...(options.headers||{}) } });
    const body = await response.json().catch(()=>({detail:response.statusText}));
    if(!response.ok) throw new Error(body.detail || JSON.stringify(body));
    return body;
  }
  function show(value){$("pgxResult").textContent=typeof value==="string"?value:JSON.stringify(value,null,2);}
  function status(label,good=false){$("pgxApiStatus").textContent=label;$("pgxApiStatus").className="tag "+(good?"green":"amber");}
  function setDecisionArea(report){
    const awaiting = report && report.status==="AWAITING_APPROVAL";
    $("pgxDecisionArea").style.display=awaiting?"block":"none";
  }
  async function connect(){
    try { const h=await api("/health");localStorage.setItem("payguardx_api_url",base());status("API ONLINE · "+h.status,true);show({health:h,api:base()}); }
    catch(e){status("API OFFLINE");show("Could not reach "+base()+". Details: "+e.message);}
  }
  async function run(){
    try {
      const key="pgx-"+Date.now()+"-"+Math.random().toString(16).slice(2);
      const payload={
        vendor_id:$("pgxVendor").value.trim(),request_id:$("pgxRequest").value.trim(),requester:$("pgxRequester").value.trim(),
        requested_account:$("pgxAccount").value.trim(),identity_verified:$("pgxIdentity").checked,document_verified:$("pgxDocument").checked
      };
      const identityRef=$("pgxIdentityRef").value.trim(), documentRef=$("pgxDocumentRef").value.trim();
      if(identityRef)payload.identity_ref=identityRef;
      if(documentRef)payload.document_ref=documentRef;
      const created=await api("/cases",{method:"POST",headers:{"Idempotency-Key":key},body:JSON.stringify(payload)});
      currentCase=created.id;
      const investigation=await api("/cases/"+encodeURIComponent(currentCase)+"/investigate?simulate_pos_timeout="+$("pgxTimeout").checked,{method:"POST"});
      const report=await api("/cases/"+encodeURIComponent(currentCase)+"/report");
      setDecisionArea(report);
      status("AGENT RUN COMPLETE · "+report.status,true);
      show({case:created.id,run_id:investigation.run_id,run_status:investigation.run_status,recovered:investigation.recovered,retries:investigation.retries,risk:investigation.risk,policy:investigation.policy,handoffs:(investigation.handoffs||[]).map(h=>({to:h.to,status:h.status})),evidence:investigation.evidence,agent_report:investigation.report,persisted_report:report});
    } catch(e){status("WORKFLOW ERROR");show("Workflow failed safely: "+e.message);}
  }
  async function refresh(){
    if(!currentCase)return show("No live case yet.");
    try { const report=await api("/cases/"+encodeURIComponent(currentCase)+"/report");setDecisionArea(report);show(report); }
    catch(e){show("Refresh failed: "+e.message);}
  }
  function reviewerAuth(){
    const secret=$("pgxReviewerSecret").value.trim();
    if(secret.length<24)throw new Error("Enter the reviewer secret configured for this API.");
    return {"X-Reviewer-Secret":secret};
  }
  async function decide(yes){
    if(!currentCase)return;
    try {
      const reviewer=$("pgxReviewer").value.trim(), reason=$("pgxReason").value.trim(), auth=reviewerAuth();
      if(!reviewer||reason.length<5)throw new Error("Enter reviewer and a reason of at least 5 characters.");
      const approval=yes ? await api("/cases/"+encodeURIComponent(currentCase)+"/approval",{method:"POST",headers:auth,body:JSON.stringify({reviewer,reason})}) : await api("/cases/"+encodeURIComponent(currentCase)+"/approval",{method:"POST",headers:auth,body:JSON.stringify({reviewer,reason:"DENY: "+reason})});
      const decision=yes ? await api("/cases/"+encodeURIComponent(currentCase)+"/decision",{method:"POST",headers:auth,body:JSON.stringify({reviewer,reason,approval_id:approval.approval_id})}) : approval;
      const [report,audit]=await Promise.all([api("/cases/"+encodeURIComponent(currentCase)+"/report"),api("/audit/verify")]);
      setDecisionArea(report);status(yes?"HUMAN APPROVED · MOCK ACTION":"HUMAN DENIED · NO ACTION",true);show({decision,final_report:report,audit_integrity:audit});
    } catch(e){status("DECISION NOT APPLIED");show("No action confirmed. "+e.message);}
  }
  async function prepareTrueForgeToken(){
    if(!currentCase)return;
    try{
      const auth=reviewerAuth(), reason=$("pgxReason").value.trim();
      if(reason.length<5)throw new Error("Enter the review reason first.");
      const result=await api("/cases/"+encodeURIComponent(currentCase)+"/approval",{method:"POST",headers:auth,body:JSON.stringify({reviewer:"TrueForge human approval",reason})});
      $("pgxTfToken").style.display="block";
      $("pgxTfToken").textContent="CASE: "+currentCase+"\nONE-TIME APPROVAL ID: "+result.approval_id+"\nCopy only the approval ID into the TrueForge agent conversation. Then invoke apply_mock_vendor_change for this case. Wait for the native TrueForge Allow/Deny prompt.";
      status("TOKEN PREPARED · WAITING FOR TRUEFORGE",true);
      show({token_prepared:true,case_id:currentCase,reviewer:result.reviewer,scope:result.scope,single_use:result.single_use});
    }catch(e){status("TOKEN NOT PREPARED");show("Could not prepare TrueForge token: "+e.message);}
  }
  async function recordTrueForgeDenial(){
    if(!currentCase)return;
    try{
      const auth=reviewerAuth(), reason=$("pgxReason").value.trim();
      if(reason.length<5)throw new Error("Enter the reason for denial.");
      const result=await api("/cases/"+encodeURIComponent(currentCase)+"/approval",{method:"POST",headers:auth,body:JSON.stringify({reviewer:"TrueForge human approval",reason:"DENY: Native TrueForge tool approval was denied. "+reason})});
      const [report,audit]=await Promise.all([api("/cases/"+encodeURIComponent(currentCase)+"/report"),api("/audit/verify")]);
      setDecisionArea(report);status("TRUEFORGE DENIAL RECORDED · NO ACTION",true);show({native_denial_recorded:result,final_report:report,audit_integrity:audit});
    }catch(e){status("DENIAL NOT RECORDED");show("Denial was not recorded: "+e.message);}
  }
  async function inspect(path,label){
    try{
      if(path.includes("/cases/")&&!currentCase)return show("Run a case first.");
      const data=await api(path.replace("{case}",encodeURIComponent(currentCase||"")));
      status(label,true);show(data);
    }catch(e){status(label+" FAILED");show("Could not load "+path+": "+e.message);}
  }
  function mount(){
    const head=document.querySelector("#dashboard .pagehead");
    if(!head||$("pgxBackendPanel"))return;
    head.insertAdjacentHTML("afterend",panel);
    $("pgxApiBase").value=defaultBase();
    $("pgxConnect").addEventListener("click",connect);
    $("pgxRun").addEventListener("click",run);
    $("pgxRefresh").addEventListener("click",refresh);
    $("pgxApprove").addEventListener("click",()=>decide(true));
    $("pgxDeny").addEventListener("click",()=>decide(false));
    $("pgxPrepareTF").addEventListener("click",prepareTrueForgeToken);
    $("pgxRecordTFDeny").addEventListener("click",recordTrueForgeDenial);
    $("pgxTrace").addEventListener("click",()=>inspect("/cases/{case}/trace","AGENT TRACE"));
    $("pgxReport").addEventListener("click",()=>inspect("/cases/{case}/report","CASE REPORT"));
    $("pgxEvidence").addEventListener("click",()=>inspect("/cases/{case}/evidence","EVIDENCE FINDINGS"));
    $("pgxToolHistory").addEventListener("click",()=>inspect("/cases/{case}/tools","TOOL CALL HISTORY"));
    $("pgxAudit").addEventListener("click",()=>inspect("/audit/verify","AUDIT CHAIN"));
    $("pgxMemory").addEventListener("click",()=>inspect("/memory","PERSISTENT MEMORY"));
    $("pgxAgents").addEventListener("click",()=>inspect("/agents","AGENT ROSTER"));
    connect();
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",mount);else mount();
})();
