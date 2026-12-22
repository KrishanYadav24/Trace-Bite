import { useEffect, useState, type FormEvent } from 'react';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, EvidenceLabel, Header, Notice, Panel } from './components/ui';

type Kind = 'hospital' | 'laboratory';
type Submission = {id:string; kind:Kind; state:string; received_at:string; evidence_id?:string; duplicate?:boolean};
type Detail = Submission & {version:number; evidence_version_id?:string; fields:Record<string,unknown>; flags:{field:string;code:string}[];
  locators: Record<string,{kind:string;locator:string;excerpt?:string}[]>; reason:string; has_original_file:boolean};
const labels = (value:string) => value.replaceAll('_',' ');
const display = (value:unknown) => value === null || value === undefined ? '' :
  typeof value === 'string' ? value : JSON.stringify(value);

export function ProfessionalCenter({kind}: {kind?: Kind}) {
  const {staff} = useAuth();
  const [history,setHistory] = useState<Submission[]>([]);
  const [requests,setRequests] = useState<{id:string;summary:string;requested_at:string;response_submission_id:string|null}[]>([]);
  const [detail,setDetail] = useState<Detail>();
  const [pending,setPending] = useState(false);
  const [initial,setInitial] = useState(true);
  const [error,setError] = useState('');
  const [message,setMessage] = useState('');
  const [mode,setMode] = useState<'file'|'structured'>('file');
  const [updates,setUpdates] = useState<Record<string,string>>({});
  const reviewer = !kind;
  const csrf = staff?.csrf_token;
  async function historyList() {
    const result = await api<{items:Submission[]}>('/submissions' + (kind ? '?kind='+kind : ''));
    setHistory(result.items);
    if (kind) setRequests((await api<{items:typeof requests}>('/professional-requests')).items);
  }
  async function loadSubmission(id: string) {
    setDetail(await api<Detail>('/submissions/'+id));
    setUpdates({});
  }
  useEffect(() => {
    setInitial(true);
    setDetail(undefined);
    historyList().catch(failure => setError(failure.message)).finally(() => setInitial(false));
  },[kind]);

  async function actions(run: () => Promise<void>) {
    setPending(true);setError('');setMessage('');
    try {await run();}
    catch (failure) {setError((failure as Error).message);}
    finally {setPending(false);}
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const inputs = new FormData(form);
    if (!kind) return;
    await actions(async () => {
      const ref = String(inputs.get('report_ref') || '');
      const investigationId = String(inputs.get('investigation_id') || '');
      const metadata = {external_submission_id:ref || undefined,investigation_id:investigationId || undefined};
      let body;
      if (mode === 'file') {
        const staged = new FormData();
        const file = inputs.get('file');
        if (!(file instanceof File) || !file.size) throw new Error('Choose a synthetic report.');
        staged.set('file',file);
        staged.set('purpose',kind);
        const saved = await api<{id:string}>('/uploads',{method:'POST',body:staged},csrf);
        body = {metadata,upload_id:saved.id};
      } else {
        let fields;
        try {fields = JSON.parse(String(inputs.get('structured')));}
        catch {throw new Error('Enter valid JSON for one structured report.');}
        body = {metadata,fields};
      }
      const submission = await api<Submission>('/'+kind+'-submissions',json('POST',body),csrf);
      setMessage(submission.duplicate ? 'Duplicate document. The existing acknowledgement was reused.' : 'Report received. Review the extraction before acceptance.');
      form.reset();
      await Promise.all([loadSubmission(submission.id),historyList()]);
    });
  }
  async function correct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail) return;
    const reason = new FormData(event.currentTarget).get('reason');
    await actions(async () => {
      const mapped = Object.fromEntries(Object.entries(updates).map(([key,value]) => {
        const text = value.trim();
        if (!text) return [key,null];
        if (['food_exposures','symptoms','clinical_test_results'].includes(key) && text.startsWith('[')) {
          try {return [key,JSON.parse(text)];} catch {throw new Error('Check the JSON list for '+labels(key)+'.');}
        }
        return [key,text];
      }));
      await api('/submissions/'+detail.id+'/corrections',
        json('POST',{expected_version:detail.version,field_updates:mapped,reason}),csrf);
      setMessage('Correction saved with its own revision.');
      await Promise.all([loadSubmission(detail.id),historyList()]);
    });
  }
  async function review(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail) return;
    const form = new FormData(event.currentTarget);
    await actions(async () => {
      await api('/submissions/'+detail.id+'/review',json('POST',{
        expected_version:detail.version,decision:form.get('decision'),reason:form.get('reason'),
        acknowledged_unknowns:form.get('acknowledged') === 'on',
      }),csrf);
      setMessage('Review decision saved.');
      await Promise.all([loadSubmission(detail.id),historyList()]);
    });
  }
  return <><Header title={reviewer ? 'Professional evidence review' : kind === 'hospital' ? 'Hospital report submission' : 'Laboratory report submission'}
    lead={reviewer ? 'Check extracted fields and uncertainty before accepting evidence.' : 'Upload or enter a synthetic report, then verify the extracted details.'}/>
    {error && <Notice variant="error">{error}</Notice>}{message && <Notice variant="success">{message}</Notice>}
    <div className="work-grid">
      {!reviewer && <Panel><h2>New synthetic report</h2>
        <form onSubmit={submit}>
          <label>Submission method<select value={mode} onChange={event => setMode(event.target.value as 'file'|'structured')}>
            <option value="file">Upload PDF, CSV, or JSON</option><option value="structured">Structured JSON fields</option>
          </select></label>
          {mode === 'file' ? <label>Synthetic report<input type="file" name="file" accept=".pdf,.csv,.json,.txt" required/></label>
            : <label>Report fields (JSON object)<textarea name="structured" required placeholder={kind==='hospital' ?
              '{"report_ref":"SYN-H-123","symptoms":["nausea"]}' : '{"report_ref":"SYN-L-123","sample_id":"SYN-001","outcome":"pending"}'}/></label>}
          <label>External reference (optional)<input name="report_ref" maxLength={160}/></label>
          {kind === 'laboratory' && <label>Investigation reference (optional)<input name="investigation_id" maxLength={36}/></label>}
          <Button disabled={pending}>{pending?'Processing…':'Submit for review'}</Button>
        </form>
      </Panel>}
      <Panel><h2>Submission history</h2>
        {history.length ? <ul className="record-list">{history.map(item => <li key={item.id}>
          <strong>{labels(item.kind)} · {labels(item.state)}</strong>
          <span>{new Date(item.received_at).toLocaleString()}</span>
          <span>{item.id}</span>
          <Button className="secondary" disabled={pending} onClick={() => void actions(() => loadSubmission(item.id))}>Open extraction</Button>
        </li>)}</ul> : <Notice>{initial?'Loading submissions…':'No submissions in this workspace.'}</Notice>}
      </Panel>
    </div>
    {kind&&<Panel><h2>Authorised evidence requests</h2>
      {!requests.length&&<p>No requests have been received.</p>}
      <ul className="record-list">{requests.map(item=><li key={item.id}><strong>{item.summary}</strong><span>{new Date(item.requested_at).toLocaleString()}</span>
        {item.response_submission_id?<span>Response linked: {item.response_submission_id}</span>:<form onSubmit={event=>{
          event.preventDefault();const data=new FormData(event.currentTarget);
          void actions(async()=>{await api('/professional-requests/'+item.id+'/response',json('POST',{submission_id:data.get('submission_id')}),csrf);await historyList();setMessage('Response linked.');});
        }}><label>Link a submission<select name="submission_id" required><option value="">Select your submission</option>{history.map(row=><option key={row.id} value={row.id}>{row.id} · {row.state}</option>)}</select></label><Button disabled={pending||!history.length}>Link response</Button></form>}
      </li>)}</ul>
    </Panel>}
    {detail && <Panel className="advisories">
      <h2>Extraction for {detail.kind} report</h2>
      <p>Revision {detail.version} · {labels(detail.state)}. {detail.reason}</p>
      {detail.evidence_version_id && <p>Evidence version ID for investigation feedback <code>{detail.evidence_version_id}</code></p>}
      {detail.has_original_file && <a href={'/api/v1/submissions/'+detail.id+'/original'} download>Download original privately</a>}
      {detail.flags.length > 0 && <Notice>{detail.flags.map((flag,index) => <div key={index}>
        {labels(flag.field)}: {labels(flag.code)}
      </div>)}</Notice>}
      <form onSubmit={correct}>
        <div className="work-grid">{Object.entries(detail.fields).map(([name,value]) => <div key={name} className="extract-field">
          <label>{labels(name)}
            <input value={updates[name] ?? display(value)} onChange={event => setUpdates({...updates,[name]:event.target.value})}
              disabled={detail.state==='accepted'} placeholder="Unknown or missing" maxLength={12000}/>
          </label>
          {value === null && <EvidenceLabel state="missing"/>}
          {(detail.locators[name] ?? []).slice(-3).map((locator,index) =>
            <p key={index} className="muted">{labels(locator.kind)} · {locator.locator}{locator.excerpt ? ' · '+locator.excerpt : ''}</p>)}
        </div>)}</div>
        {detail.state !== 'accepted' && <>
          <label>Reason for correction<input name="reason" required maxLength={1000}/></label>
          <Button disabled={pending || !Object.keys(updates).length}>Save corrected extraction</Button>
        </>}
      </form>
      {reviewer && detail.state !== 'accepted' && <form onSubmit={review} className="advisories">
        <h2>Human review</h2>
        <label>Decision<select name="decision"><option value="accept">Accept attributed evidence</option>
          <option value="return">Return for correction</option></select></label>
        <label>Review rationale<textarea name="reason" required maxLength={1000}/></label>
        <label className="check"><input type="checkbox" name="acknowledged"/>I reviewed the flagged and missing fields.</label>
        <Button disabled={pending}>Save review</Button>
      </form>}
    </Panel>}
  </>;
}
