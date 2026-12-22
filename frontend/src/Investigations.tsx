import { useEffect, useState, type FormEvent } from 'react';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, EvidenceLabel, Header, Notice, Panel } from './components/ui';

type Investigation = {id:string; title:string; status:string; case_definition:string};
type Review = {decision:string; reason:string; revision:number; choice_id:string|null};
type Finding = {id:string; code:string; detail:string; choices:{id:string;label:string}[]; review:Review|null};
type Duplicate = {id:string; case_ids:string[]; category:string; rationale:string[]; revision:number};
type Evidence = {id:string; version_id:string; version:number; extraction:string; verification:string;
  source:{id:string;kind:string;submitted_at:string;document_reference:string|null}; fields:{
    path:string;raw:unknown;normalized:unknown;state:string;locator:{kind:string;reference:string};
  }[]; collections:{id:string; label:string; outcome:string;collection_date:string|null}[]};
type Exposure = {id:string; case_ids:string[]; food:{raw:string|null}; branch_details:{name:string}|null;
  timing:{start:string|null;end:string|null;state:string}; recipes:{id:string;revision:number;ingredients:{id:string;name:{raw:string};
    deliveries:{id:string;batch_id:string|null;batch:string|null;supplier:string}[]}[]}[]};
type Integration = {investigation:Investigation; case_count:number; original_case_count:number; evidence:Evidence[];
  exposures:Exposure[]; findings:Finding[]; duplicate_candidates:Duplicate[];
  relationships:{id:string;from:string;to:string;relationship:string;reason:string}[]};
const plain = (value:string) => value.replaceAll('_',' ');
const local = (value:string|null) => value ? new Date(value).toLocaleString() : 'Unknown';
const text = (value:unknown) => value === null || value === undefined ? '—' :
  typeof value === 'string' ? value : JSON.stringify(value);

function EvidenceCard({item}: {item:Evidence}) {
  return <details className="investigation-detail"><summary>{plain(item.source.kind)} · {item.id.slice(0,8)} · version {item.version}</summary>
    <p>{local(item.source.submitted_at)} · {plain(item.extraction)} · {item.verification}</p>
    {item.source.document_reference && <a href={'/api/v1/submissions/'+item.source.document_reference+'/original'} download>Download scoped original</a>}
    {item.collections.map(lab => <p key={lab.id}>{lab.label} · {lab.outcome} · collected {local(lab.collection_date)}</p>)}
    <div className="evidence-table"><table><thead><tr><th>Field</th><th>Original</th><th>Normalized</th><th>Source location</th></tr></thead>
      <tbody>{item.fields.map((field,index) => <tr key={index}><th scope="row">{field.path}</th><td>{text(field.raw)}</td>
        <td>{text(field.normalized)} · {field.state}</td><td>{field.locator.reference}</td></tr>)}</tbody></table></div>
  </details>;
}

export function Investigations() {
  const {staff} = useAuth();
  const [list,setList] = useState<Investigation[]>([]);
  const [selected,setSelected] = useState('');
  const [integration,setIntegration] = useState<Integration>();
  const [filtered,setFiltered] = useState<Evidence[]|null>(null);
  const [intake,setIntake] = useState<{id:string;kind:string;case_id:string|null;recorded_at:string}[]>();
  const [working,setWorking] = useState(false);
  const [error,setError] = useState('');
  const [status,setStatus] = useState('');
  const [loading,setLoading] = useState(true);
  const csrf = staff?.csrf_token;
  const base = '/investigations/'+selected;

  useEffect(() => {
    api<{items:Investigation[]}>('/investigations').then(data => setList(data.items))
      .catch(failure => setError(failure.message)).finally(() => setLoading(false));
  },[]);
  useEffect(() => {
    let active = true;
    setIntegration(undefined); setFiltered(null);
    setError(''); setStatus('');
    if (selected) api<Integration>(base+'/integration').then(data => {if (active) setIntegration(data);})
      .catch(failure => {if (active) setError(failure.message);});
    return () => {active=false;};
  },[selected,base]);
  async function act(action:() => Promise<void>) {
    setWorking(true);setError('');setStatus('');
    try {await action();}
    catch (failure) {setError((failure as Error).message);}
    finally {setWorking(false);}
  }
  async function refresh() {
    setIntegration(await api<Integration>(base+'/integration'));
    setFiltered(null);
  }
  async function create(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    await act(async () => {
      const result = await api<Investigation>('/investigations',json('POST',values),csrf);
      setList([result,...list]);setSelected(result.id);
    });
  }
  async function finding(event:FormEvent<HTMLFormElement>, item:Finding) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const choice = String(data.get('choice_id') || '');
    await act(async () => {
      await api(base+'/findings/'+item.id+'/review',json('POST',{
        decision:choice?'link_candidate':data.get('decision'),choice_id:choice||null,reason:data.get('reason'),
        expected_revision:item.review?.revision??0,
      }),csrf);
      await refresh();setStatus('Finding review saved.');
    });
  }
  async function duplicate(event:FormEvent<HTMLFormElement>, item:Duplicate) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const decision = String(data.get('decision'));
    await act(async () => {
      await api(base+'/duplicates/'+item.id+'/review',json('POST',{
        decision,expected_revision:item.revision,reason:data.get('reason'),
        keep_case_id:decision==='merge'?data.get('keep_case_id'):null,
      }),csrf);
      await refresh();setStatus('Duplicate decision saved.');
    });
  }
  async function filterEvidence(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    for (const [key,value] of values) if (value) params.set(key,String(value));
    await act(async () => setFiltered((await api<{items:Evidence[]}>(base+'/evidence?'+params)).items));
  }

  return <><Header title="Investigator workspace" lead="Review attributed evidence, reconstructed exposures, and duplicate candidates."/>
    {error && <Notice variant="error">{error}</Notice>}{status && <Notice variant="success">{status}</Notice>}
    <div className="work-grid"><Panel><h2>Assigned investigations</h2>
      {loading ? <Notice>Loading assigned investigations…</Notice> : <label>Investigation<select value={selected} disabled={working}
        onChange={event => setSelected(event.target.value)}><option value="">Choose an investigation</option>
        {list.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}
      </select></label>}
      {integration && <p>{integration.investigation.case_definition}</p>}
    </Panel><Panel><details><summary>Create an investigation</summary><form onSubmit={create}>
      <label>Investigation title<input name="title" required maxLength={160}/></label>
      <label>Case definition<textarea name="case_definition" required maxLength={1200}/></label>
      <Button disabled={working}>Create investigation</Button>
    </form></details></Panel></div>
    {selected && !integration && !error && <Notice>Loading scoped evidence…</Notice>}
    {integration && <>
        <div className="work-grid">
          <Panel><h2>Evidence and provenance</h2>
            <p>{integration.case_count} reviewed-count case group(s) from {integration.original_case_count} original records.</p>
            <details><summary>Filter evidence or retrieve a version</summary><form onSubmit={filterEvidence}>
              <label>Source<select name="source"><option value="">All sources</option>{['complaint','hospital','laboratory','inspection','registry']
                .map(source => <option key={source}>{source}</option>)}</select></label>
              <label>Evidence ID (optional)<input name="evidence_id"/></label>
              <label>Version ID (optional)<input name="version_id"/></label>
              <div className="actions"><Button disabled={working}>Apply filters</Button>
                <Button type="button" className="secondary" onClick={() => setFiltered(null)}>Clear filters</Button></div>
            </form></details>
            {(filtered??integration.evidence).slice(0,60).map(row => <EvidenceCard key={row.version_id} item={row}/>)}
            {!(filtered??integration.evidence).length && <Notice>No linked evidence matches this selection.</Notice>}
          </Panel>
          <Panel><h2>Evidence conflicts and gaps</h2>
            {!integration.findings.length && <Notice>No findings require review.</Notice>}
            {integration.findings.slice(0,100).map(item => <details className="investigation-detail" key={item.id}>
              <summary>{plain(item.code)} · {item.review ? plain(item.review.decision) : 'Awaiting review'}</summary>
              <p>{item.detail}</p>{item.review && <p>{item.review.reason}</p>}
              <form onSubmit={event => void finding(event,item)}>
                {item.choices.length>0 && <label>Candidate identity<select name="choice_id">
                  <option value="">Preserve the original identity</option>
                  {item.choices.map(choice => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
                </select></label>}
                <label>Review decision<select name="decision"><option value="retain_uncertainty">Retain uncertainty</option>
                  <option value="resolved">Mark reviewed and resolved</option></select></label>
                <label>Reason<textarea name="reason" required maxLength={1200}/></label>
                <Button disabled={working}>Save review</Button>
              </form>
            </details>)}
          </Panel>
        </div>
        <div className="work-grid"><Panel><h2>Possible duplicate cases</h2>
          {!integration.duplicate_candidates.length && <Notice>No candidate pairs in scope.</Notice>}
          {integration.duplicate_candidates.slice(0,60).map(item => <details className="investigation-detail" key={item.id}>
            <summary>{item.case_ids.map(id => id.slice(0,8)).join(' / ')} · {plain(item.category)}</summary>
            <ul className="record-list">{item.rationale.map((reason,index) => <li key={index}>{reason}</li>)}</ul>
            <form onSubmit={event => void duplicate(event,item)}>
              <label>Review outcome<select name="decision"><option value="defer">Keep as possible</option>
                <option value="separate">Distinct records</option><option value="merge">Confirm duplicate</option></select></label>
              <label>Retain case if confirmed<select name="keep_case_id">{item.case_ids.map(id => <option key={id}>{id}</option>)}</select></label>
              <label>Reason<textarea name="reason" required maxLength={1200}/></label><Button disabled={working}>Save decision</Button>
            </form>
          </details>)}
        </Panel><Panel><h2>Reconstructed exposures</h2>
          {integration.exposures.slice(0,70).map(meal => <details className="investigation-detail" key={meal.id}>
            <summary>{meal.food.raw || 'Unknown food'} · {meal.branch_details?.name || 'Unresolved location'}</summary>
            <p>{meal.timing.state==='known' ? local(meal.timing.start) : 'Unknown consumption time'}</p>
            {!meal.recipes.length && <EvidenceLabel state="missing"/>}
            {meal.recipes.map(recipe => <div key={recipe.id}><h3>Recipe revision {recipe.revision}</h3>
              <ul className="record-list">{recipe.ingredients.map(ingredient => <li key={ingredient.id}>
                <strong>{ingredient.name.raw}</strong>
                {ingredient.deliveries.map(delivery => <span key={delivery.id}>{delivery.supplier} · {delivery.batch??'Unknown batch'} · candidate use</span>)}
              </li>)}</ul>
            </div>)}
          </details>)}
        </Panel></div>
        {staff?.is_synthetic && staff.roles.includes('investigator') && <Panel className="advisories"><h2>Synthetic intake</h2>
          <Button className="secondary" disabled={working} onClick={() => void act(async () => {
            setIntake((await api<{items:NonNullable<typeof intake>}>('/investigations/intake')).items);
          })}>Load unassigned and recent reports</Button>
          {intake && <form onSubmit={event => {
            event.preventDefault();const form=new FormData(event.currentTarget);
            void act(async()=>{await api(base+'/evidence-links',json('POST',Object.fromEntries(form)),csrf);await refresh();setStatus('Evidence linked.');});
          }}>
            <label>Report version<select name="evidence_version_id" required><option value="">Choose a report</option>
              {intake.map(item => <option key={item.id} value={item.id}>{item.kind} · {item.id.slice(0,8)} · {local(item.recorded_at)}</option>)}
            </select></label><label>Why this report belongs in the investigation<input name="reason" required maxLength={1200}/></label>
            <Button disabled={working}>Link report</Button>
          </form>}
        </Panel>}
    </>}
  </>;
}
