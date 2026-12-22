import { useEffect, useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, Header, Notice, Panel } from './components/ui';
import { CountChart, GeoDistribution } from './Overview';

type Recommendation = {id:string; priority:number; action:string; reason:string; missing_evidence:string;
  expected_usefulness:string; feasibility:string; urgency:string; estimated_cost:string; availability:string;
  privacy:string; responsible_stakeholder:string; hypothesis_ids:string[]; limitations:string;state?:string;disposition_reason?:string};
type Snapshot = {outcome:string; model_version:string; run_number:number; limitations:string[];
  affected_case_groups?:number;candidate_cluster_count?:number;model_assumptions?:string[];
  scientific_references?:{id:string;title:string;url:string}[];
  statistics?:{case_count:number;observed_people:number;symptom_frequencies:Record<string,number>;onset_curve_utc:Record<string,number>;
    food_exposure_frequencies:Record<string,number>;restaurant_exposure_frequencies:Record<string,number>;geography:{latitude:number;longitude:number;case_groups:number}[];
    geography_note:string; laboratory_findings:{evidence_version_id:string;sample_type:string;outcome:string;verification:string}[];
    supply_chain:{delivery_revision_id:string;restaurant:string;food:string;ingredient:string;supplier:string;batch:string}[]};
  recommendations:Recommendation[]; hypotheses:{id:string;label:string;rank:number;support_level:string;dimension:string;explanation?:string;
    supporting_evidence_ids?:string[];contradictory_evidence_ids?:string[];missing_evidence?:string[]}[]};
type Version = {id:string;version:number;review:string;run_id:string;snapshot?:Snapshot};
type Request = {id:string;kind:string;summary:string;state:string};
type Difference = {previous_leading_source_key:string|null;current_leading_source_key:string|null;
  new_evidence_version_ids:string[]; hypothesis_changes:{hypothesis_key:string;movement:string;reason:string;
    direct_new_evidence_version_ids:string[]; competing_new_evidence_version_ids:string[]}[]};
type Feedback = {id:string;state:string;submitted_version_id:string;accepted_version_id:string|null;
  review_reason:string|null;source_kind:string;source_verification:string;source_reference:string|null;
  record:{kind:string;reference:string;summary:string}|null;reanalysis_report_version_id:string|null;difference?:Difference};
type Workspace = {versions:Version[];requests:Request[];recipients:{id:string;name:string}[];feedback:Feedback[]};
type ProfessionalRequest = {id:string;organisation_id:string;summary:string;response_submission_id:string|null};
type ProfessionalRequests = {items:ProfessionalRequest[];recipients:{id:string;name:string;kind:string}[]};
type Delivery = {delivery_id:string;receipt:string;received_at?:string;acknowledged_at?:string;report:Version;requests:Request[]};
type DeliveryStatus = {id:string;version_id:string;recipient_id:string;receipt:string;status:string;delivered_at:string;acknowledged_at:string|null};
const words = (value:string) => value.replaceAll('_',' ');
const requestKinds = ['records','interviews','laboratory','inspection','environmental'];

function Recommendations({items,update,pending}:{items:Recommendation[];update?:(id:string,body:unknown)=>void;pending?:boolean}) {
  return <ol className="record-list">{items.map(item=><li key={item.id}>
    <strong>{item.priority}. {item.action}</strong><span>{item.reason}</span>
    <span>{item.missing_evidence}</span>
    <span>{words(item.expected_usefulness)} usefulness · {words(item.feasibility)} feasibility · {item.urgency} · {item.estimated_cost} cost</span>
    <span>{item.responsible_stakeholder} · {item.availability} · {item.privacy}</span>
    <span>Related hypotheses {item.hypothesis_ids.map(id=>id.slice(0,8)).join(', ')}</span>
    <small>{item.limitations}</small>
    {update&&<><span>Disposition: {words(item.state||'pending')} {item.disposition_reason||''}</span><form onSubmit={event=>{
      event.preventDefault();update(item.id,Object.fromEntries(new FormData(event.currentTarget)));
    }}><label>Status<select name="state" defaultValue={item.state==='pending'?'reviewed':item.state}><option value="reviewed">Reviewed</option><option value="requested">Requested</option><option value="completed">Completed</option><option value="rejected">Rejected</option></select></label>
      <label>Reason<input name="reason" required maxLength={1000}/></label><Button disabled={pending}>Save action status</Button></form></>}
  </li>)}</ol>;
}

function ReportContents({snapshot}:{snapshot:Snapshot}) {
  return <><p>Run {snapshot.run_number} · {words(snapshot.outcome)} · {snapshot.model_version}</p>
    {snapshot.statistics&&typeof snapshot.statistics.case_count==='number'&&<><p>{snapshot.affected_case_groups} affected groups · {snapshot.statistics.observed_people} observed groups · {snapshot.candidate_cluster_count} candidate clusters</p>
      <details><summary>Saved epidemiological findings</summary><div className="work-grid"><div><h3>Symptoms</h3><CountChart entries={snapshot.statistics.symptom_frequencies} empty="No symptoms."/>
        <h3>Onset</h3><CountChart entries={snapshot.statistics.onset_curve_utc} empty="No exact onset dates."/></div>
        <div><h3>Food exposures</h3><CountChart entries={snapshot.statistics.food_exposure_frequencies} empty="No linked foods."/>
        <h3>Restaurant exposure locations</h3><GeoDistribution cells={snapshot.statistics.geography} note={snapshot.statistics.geography_note}/></div></div>
      </details><details><summary>Laboratory and supply-chain findings</summary><h3>Laboratory evidence</h3><ul className="record-list">{snapshot.statistics.laboratory_findings.map((item,index)=><li key={index}>
        <strong>{words(item.sample_type)} · {item.outcome} · {item.verification}</strong><span>{item.evidence_version_id}</span></li>)}</ul>
        <h3>Candidate supply-chain paths</h3><ul className="record-list">{snapshot.statistics.supply_chain.map((item,index)=><li key={index}>
          <strong>{item.restaurant} · {item.food}</strong><span>{item.ingredient} · {item.supplier} · {item.batch}</span><span>Delivery {item.delivery_revision_id}</span></li>)}</ul></details></>}
    <ul className="record-list">{snapshot.hypotheses.map(item=><li key={item.id}>
      <strong>{words(item.dimension)} {item.rank}. {item.label}</strong><span>{words(item.support_level)}</span>
      {item.explanation&&<span>{item.explanation}</span>}
      {item.supporting_evidence_ids&&<details><summary>Supporting and contradictory evidence</summary><p>Supporting: {item.supporting_evidence_ids.join(', ')||'None attributed'}</p>
        <p>Contradictory: {item.contradictory_evidence_ids?.join(', ')||'None attributed'}</p><p>Missing: {item.missing_evidence?.join('; ')||'None recorded'}</p></details>}
    </li>)}</ul>
    <h3>Recommended actions</h3><Recommendations items={snapshot.recommendations}/>
    <details><summary>Scientific references and model assumptions</summary><ul>{snapshot.scientific_references?.map(source=><li key={source.id}><a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></li>)}</ul><ul>{snapshot.model_assumptions?.map(note=><li key={note}>{note}</li>)}</ul></details>
    <ul>{snapshot.limitations.map(note=><li key={note}>{note}</li>)}</ul></>;
}

export function ReportWorkflow() {
  const {investigationId}=useParams();
  const {staff}=useAuth();
  const base='/investigations/'+investigationId;
  const [workspace,setWorkspace]=useState<Workspace>();
  const [professional,setProfessional]=useState<ProfessionalRequests>();
  const [deliveries,setDeliveries]=useState<DeliveryStatus[]>([]);
  const [runs,setRuns]=useState<{id:string;number:number;outcome:string}[]>([]);
  const [run,setRun]=useState('');
  const [actions,setActions]=useState<Recommendation[]>([]);
  const [report,setReport]=useState<Version>();
  const [feedback,setFeedback]=useState<Feedback>();
  const [error,setError]=useState('');
  const [message,setMessage]=useState('');
  const [pending,setPending]=useState(false);
  const [manual,setManual]=useState(false);
  const reviewer=staff?.roles.includes('reviewer');

  async function refresh() {
    const [work,history,requests]=await Promise.all([api<Workspace&{deliveries:DeliveryStatus[]}>(base+'/reports'),api<{items:typeof runs}>(base+'/hypothesis-runs'),api<ProfessionalRequests>(base+'/professional-requests')]);
    setWorkspace(work);setRuns(history.items);setDeliveries(work.deliveries||[]);setProfessional(requests);
  }
  useEffect(()=>{refresh().catch(failure=>setError(failure.message));},[base]);
  async function perform(operation:()=>Promise<void>) {
    setPending(true);setError('');setMessage('');
    try {await operation();} catch(failure) {setError((failure as Error).message);}
    finally {setPending(false);}
  }
  function post<T>(path:string,body:unknown) {return api<T>(base+path,json('POST',body),staff?.csrf_token);}
  async function readReport(id:string) {setReport(await api<Version>(base+'/reports/'+id));}
  function submitFeedback(event:FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form=event.currentTarget;const data=new FormData(form);
    void perform(async()=>{
      const body=manual?{record:{kind:data.get('kind'),reference:data.get('reference'),summary:data.get('summary')}}
        :{evidence_version_id:data.get('evidence_version_id')};
      setFeedback(await post<Feedback>('/feedback',{...body,request_id:data.get('request_id')||null}));
      form.reset();await refresh();setMessage('Evidence staged for independent review.');
    });
  }

  return <>
    <Header title="Investigation reports and feedback" lead="Review evidence gaps, prepare an academic report and record changes after independent review."/>
    <p><Link to={base.replace('/investigations','/workspace/investigations')+'/hypotheses'}>Return to hypotheses</Link></p>
    {error&&<Notice variant="error">{error}</Notice>}{message&&<Notice variant="success">{message}</Notice>}
    <Panel>
      <h2>Evidence collection priorities</h2>
      <label>Saved analysis<select value={run} disabled={pending} onChange={event=>{
        const id=event.target.value;setRun(id);setActions([]);
        if(id) void perform(async()=>setActions((await api<{items:Recommendation[]}>(base+'/hypothesis-runs/'+id+'/recommendations')).items));
      }}><option value="">Choose analysis</option>{runs.map(row=><option value={row.id} key={row.id}>Run {row.number} · {words(row.outcome)}</option>)}</select></label>
      {run&&<><p>Priorities use qualitative rules. Numerical information gain requires calibrated outcome assumptions.</p><Recommendations items={actions} pending={pending} update={(id,body)=>void perform(async()=>{
        await post('/hypothesis-runs/'+run+'/recommendations/'+id,body);setActions((await api<{items:Recommendation[]}>(base+'/hypothesis-runs/'+run+'/recommendations')).items);
      })}/>
        <Button disabled={pending} onClick={()=>void perform(async()=>{setReport(await post<Version>('/reports',{run_id:run}));await refresh();setMessage('Report version prepared.');})}>Prepare report</Button></>}
    </Panel>
    <div className="work-grid">
      <Panel><h2>Report history</h2>
        <ul className="record-list">{workspace?.versions.map(item=><li key={item.id}><button onClick={()=>void perform(()=>readReport(item.id))} disabled={pending}>Version {item.version} · {item.review}</button></li>)}</ul>
        <h3>Simulated deliveries</h3><ul className="record-list">{deliveries.map(item=><li key={item.id}><strong>{item.status} · {item.receipt}</strong><span>{new Date(item.delivered_at).toLocaleString()} · {item.acknowledged_at?'Acknowledged '+new Date(item.acknowledged_at).toLocaleString():'Awaiting acknowledgement'}</span></li>)}</ul>
      </Panel>
      <Panel><h2>Evidence requests</h2>
        <ul className="record-list">{workspace?.requests.map(item=><li key={item.id}><strong>{words(item.kind)} · {item.state}</strong><span>{item.summary}</span></li>)}</ul>
        {workspace?.requests.length===0&&<p>No requests received.</p>}
      </Panel>
    </div>
    <Panel><h2>Professional evidence requests</h2>
      <ul className="record-list">{professional?.items.map(item=><li key={item.id}><strong>{professional.recipients.find(row=>row.id===item.organisation_id)?.name||'Professional organisation'}</strong><span>{item.summary}</span>
        {item.response_submission_id?<span>Response submission {item.response_submission_id} · <Link to="/workspace/evidence-review">Review evidence</Link></span>:<span>Awaiting response</span>}</li>)}</ul>
      {!!professional?.recipients.length&&<form onSubmit={event=>{event.preventDefault();const form=event.currentTarget;const data=Object.fromEntries(new FormData(form));
        void perform(async()=>{await post('/professional-requests',data);form.reset();await refresh();setMessage('Request recorded for the addressed organisation.');});
      }}><label>Organisation<select name="organisation_id">{professional.recipients.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
        <label>Evidence needed<textarea name="summary" required minLength={3} maxLength={1000}/></label><Button disabled={pending}>Send scoped evidence request</Button></form>}
    </Panel>
    {report&&<Panel><h2>Report version {report.version} · {report.review}</h2>
      <div className="actions"><a href={'/api/v1'+base+'/reports/'+report.id+'/export/pdf'} download>Download PDF</a><a href={'/api/v1'+base+'/reports/'+report.id+'/export/json'} download>Download JSON</a></div>
      {report.snapshot&&<ReportContents snapshot={report.snapshot}/>}
      {reviewer&&report.review==='draft'&&<form onSubmit={event=>{
        event.preventDefault();const data=new FormData(event.currentTarget);
        void perform(async()=>{await post('/reports/'+report.id+'/review',{decision:data.get('decision'),reason:data.get('reason')});await readReport(report.id);await refresh();});
      }}><label>Review reason<textarea name="reason" required minLength={3} maxLength={1000}/></label>
        <label>Decision<select name="decision"><option value="approved">Approve</option><option value="returned">Return</option></select></label>
        <Button disabled={pending}>Record review</Button></form>}
      {report.review==='approved'&&!!workspace?.recipients.length&&<form onSubmit={event=>{
        event.preventDefault();const data=new FormData(event.currentTarget);
        void perform(async()=>{const receipt=await post<{receipt:string}>('/reports/'+report.id+'/deliveries',{recipient_id:data.get('recipient_id')});setMessage('Simulated receipt '+receipt.receipt);await refresh();});
      }}><label>Academic sandbox recipient<select name="recipient_id">{workspace.recipients.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <Button disabled={pending}>Deliver to simulated reviewer</Button></form>}
    </Panel>}
    <div className="work-grid">
      <Panel><h2>Stage new evidence</h2>
        <form onSubmit={submitFeedback}>
          <label>Related request (optional)<select name="request_id"><option value="">No request</option>{workspace?.requests.filter(item=>item.state==='open').map(item=><option key={item.id} value={item.id}>{item.kind} · {item.summary}</option>)}</select></label>
          <label>Evidence source<select value={manual?'manual':'reviewed'} onChange={event=>setManual(event.target.value==='manual')}><option value="reviewed">Reviewed evidence version</option><option value="manual">Investigation record</option></select></label>
          {manual?<><label>Record kind<select name="kind"><option value="inspection">Inspection</option><option value="records">Records</option><option value="environmental">Environmental</option></select></label>
            <label>Reference<input name="reference" required maxLength={160}/></label><label>Summary<textarea name="summary" required minLength={3} maxLength={1000}/></label></>
            :<label>Evidence version ID<input name="evidence_version_id" required/><small>Use the version ID from a reviewed professional submission.</small></label>}
          <Button disabled={pending}>Stage evidence</Button>
        </form>
      </Panel>
      <Panel><h2>Feedback history</h2><ul className="record-list">{workspace?.feedback.map(item=><li key={item.id}>
        <button disabled={pending} onClick={()=>void perform(async()=>setFeedback(await api<Feedback>(base+'/feedback/'+item.id)))}>{item.submitted_version_id.slice(0,8)} · {item.state}</button>
      </li>)}</ul></Panel>
    </div>
    {feedback&&<Panel><h2>Feedback · {feedback.state}</h2>
      <p>Evidence version <code>{feedback.submitted_version_id}</code></p>{feedback.review_reason&&<p>{feedback.review_reason}</p>}
      <p>{words(feedback.source_kind)} · {feedback.source_verification} · {feedback.source_reference||'No external reference'}</p>
      {feedback.record?<p>{feedback.record.reference} · {feedback.record.summary}</p>:<p><Link to="/workspace/evidence-review">Review the professional source record</Link></p>}
      {reviewer&&feedback.state==='pending'&&<form onSubmit={event=>{
        event.preventDefault();const data=new FormData(event.currentTarget);
        void perform(async()=>{setFeedback(await post<Feedback>('/feedback/'+feedback.id+'/review',{decision:data.get('decision'),reason:data.get('reason')}));await refresh();});
      }}><label>Review reason<textarea name="reason" required minLength={3} maxLength={1000}/></label>
        <label>Decision<select name="decision"><option value="accepted">Accept</option><option value="returned">Return</option></select></label><Button disabled={pending}>Record feedback review</Button></form>}
      {feedback.state==='accepted'&&!feedback.reanalysis_report_version_id&&<Button disabled={pending} onClick={()=>void perform(async()=>{
        setFeedback(await post<Feedback>('/feedback/'+feedback.id+'/reanalyze',{}));await refresh();setMessage('Reanalysis saved with report history.');
      })}>Reanalyze with reviewed evidence</Button>}
      {feedback.difference&&<><h3>Ranking changes</h3><p>Previous lead {feedback.difference.previous_leading_source_key||'Unavailable'} · Current lead {feedback.difference.current_leading_source_key||'Unavailable'}</p>
        <ul className="record-list">{feedback.difference.hypothesis_changes.map(item=><li key={item.hypothesis_key}>
          <strong>{item.hypothesis_key} · {item.movement}</strong><span>{item.reason}</span>
          <span>Attributed evidence {[...item.direct_new_evidence_version_ids,...item.competing_new_evidence_version_ids].join(', ')||'None'}</span>
        </li>)}</ul></>}
      {feedback.reanalysis_report_version_id&&<Button disabled={pending} onClick={()=>void perform(()=>readReport(feedback.reanalysis_report_version_id!))}>Open resulting report</Button>}
    </Panel>}
  </>;
}

export function ReportInbox() {
  const {staff}=useAuth();
  const [items,setItems]=useState<Delivery[]>([]);
  const [error,setError]=useState('');
  const [pending,setPending]=useState(false);
  async function refresh() {setItems((await api<{items:Delivery[]}>('/sandbox/inbox')).items);}
  useEffect(()=>{refresh().catch(failure=>setError(failure.message));},[]);
  function request(event:FormEvent<HTMLFormElement>,delivery:Delivery) {
    event.preventDefault();const form=event.currentTarget;const data=new FormData(form);
    setPending(true);setError('');
    api('/sandbox/deliveries/'+delivery.delivery_id+'/requests',json('POST',{kind:data.get('kind'),summary:data.get('summary')}),staff?.csrf_token)
      .then(async()=>{form.reset();await refresh();}).catch(failure=>setError(failure.message)).finally(()=>setPending(false));
  }
  return <><Header title="Simulated Government Reviewer (Academic)" lead="Review approved synthetic reports and request additional evidence within the academic sandbox."/>
    {error&&<Notice variant="error">{error}</Notice>}
    {!items.length&&<Panel><p>No reports have been delivered.</p></Panel>}
    {items.map(item=><Panel key={item.delivery_id}><h2>Report version {item.report.version}</h2><p>Simulated receipt {item.receipt}</p>
      <p>{item.received_at&&new Date(item.received_at).toLocaleString()} {item.acknowledged_at?'Acknowledged '+new Date(item.acknowledged_at).toLocaleString():'Awaiting acknowledgement'}</p>
      <div className="actions"><a href={'/api/v1/sandbox/deliveries/'+item.delivery_id+'/export/pdf'} download>Download PDF</a><a href={'/api/v1/sandbox/deliveries/'+item.delivery_id+'/export/json'} download>Download JSON</a>
      {!item.acknowledged_at&&<Button disabled={pending} onClick={()=>{setPending(true);api('/sandbox/deliveries/'+item.delivery_id+'/acknowledge',json('POST',{}),staff?.csrf_token).then(refresh).catch(failure=>setError(failure.message)).finally(()=>setPending(false));}}>Acknowledge report</Button>}</div>
      {item.report.snapshot&&<ReportContents snapshot={item.report.snapshot}/>}
      <h3>Evidence requests</h3><ul className="record-list">{item.requests.map(row=><li key={row.id}><strong>{row.kind} · {row.state}</strong><span>{row.summary}</span></li>)}</ul>
      <form onSubmit={event=>request(event,item)}><label>Evidence needed<select name="kind">{requestKinds.map(kind=><option value={kind} key={kind}>{words(kind)}</option>)}</select></label>
        <label>Request rationale<textarea name="summary" required minLength={3} maxLength={1000}/></label><Button disabled={pending}>Request evidence</Button></form>
    </Panel>)}
  </>;
}
