import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { Core, ElementDefinition } from 'cytoscape';
import { Link, useSearchParams } from 'react-router-dom';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, EvidenceLabel, Header, Notice, Panel } from './components/ui';
import { CountChart, GeoDistribution } from './Overview';

type Investigation = {id:string; title:string; status:string; case_definition:string};
type Review = {decision:string; reason:string; revision:number; choice_id:string|null};
type Finding = {id:string; code:string; detail:string; choices:{id:string;label:string}[]; review:Review|null};
type Duplicate = {id:string; case_ids:string[]; category:string; rationale:string[]; revision:number};
type Evidence = {id:string; version_id:string; version:number; extraction:string; verification:string;
  source:{id:string;kind:string;submitted_at:string;document_reference:string|null}; fields:{
    path:string;raw:unknown;normalized:unknown;state:string;locator:{kind:string;reference:string};
  }[]; collections:{id:string; label:string; outcome:string;collection_date:string|null}[]};
type Exposure = {id:string; case_ids:string[]; food:{raw:string|null}; branch_details:{name:string;restaurant_id:string;restaurant_name:string}|null;
  timing:{start:string|null;end:string|null;state:string}; recipes:{id:string;revision:number;ingredients:{id:string;name:{raw:string};
    supplier_links:{supplier_id:string;supplier:string}[]; deliveries:{id:string;batch_id:string|null;batch:string|null;supplier:string;supplier_id:string}[]}[]}[]};
type Integration = {investigation:Investigation; case_count:number; original_case_count:number; evidence:Evidence[];
  exposures:Exposure[]; findings:Finding[]; duplicate_candidates:Duplicate[];
  cases?:{id:string;status:string;classification:string;evidence_version_ids:string[]}[];
  relationships:{id:string;from:string;to:string;relationship:string;reason:string}[]};
type Graph = {nodes:{id:string;kind:string;label:string}[];
  edges:{id:string;source:string;target:string;relation:string;state:string;evidence_version_id?:string;registry_revision_id?:string;delivery_revision_id?:string}[];
  paths?:{nodes:string[];edges:string[];status:string}[]; truncated:boolean; interpretation:string};
type Analysis = {clusters:{id:string;status:string;signal_level:string;case_ids:string[];earliest_onset:string;latest_onset:string;
  patterns:{kind:string;reference:string;linked_pairs:number}[]}[];
  unclustered_case_ids:string[];missing_timing_or_symptoms:number;missing_geography:number;graph:Graph;
  timing:{catalog_version:string;exposures:{exposure_id:string;state:string;lower_hours?:number;upper_hours?:number;
    references?:{profile_id:string;name:string;source_ids:string[]}[]}[]};
  descriptive:{case_count:number;observed_people:number;symptom_frequencies:Record<string,number>;
    food_exposure_frequencies:Record<string,number>;onset_curve_utc:Record<string,number>;uncertain_onset_day_count:number};
  output_statistics?:{restaurant_exposure_frequencies:Record<string,number>;exposure_timeline:Record<string,number>;
    geography:{latitude:number;longitude:number;case_groups:number}[];geography_note:string};
  study:{state:string;reason?:string;table?:number[][];attack_rates?:Record<string,number>;
    odds_ratio?:{value:number|null;confidence_95:(number|null)[]};relative_risk?:{value:number|null};fisher_exact_two_sided_p?:number};
  baseline:{state:string;reason?:string;observed?:number;historical_mean?:number};
  potential_pathways:{type:string;basis:string}[]};

const plain = (value:string) => value.replaceAll('_',' ');
const local = (value:string|null) => value ? new Date(value).toLocaleString() : 'Unknown';
const text = (value:unknown) => value === null || value === undefined ? '—' :
  typeof value === 'string' ? value : JSON.stringify(value);

function TraceGraph({graph}: {graph:Graph}) {
  const host = useRef<HTMLDivElement>(null);
  const core = useRef<Core|null>(null);
  const [selected,setSelected] = useState('Select a node or edge to inspect it.');
  const [failed,setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setSelected('Select a node or edge to inspect it.');
    setFailed(false);
    if (!graph.nodes.length) return;
    import('cytoscape').then(({default:cytoscape}) => {
      if (!active || !host.current) return;
      const elements:ElementDefinition[] = [...graph.nodes.map(data => ({data})),...graph.edges.map(data => ({data}))];
      const instance = cytoscape({
        container:host.current,elements, minZoom:0.15,maxZoom:3,
        layout:{name:'breadthfirst',directed:true,padding:28,animate:false},
        style:[
          {selector:'node',style:{label:'data(label)','background-color':'#0b7667',color:'#183343',
            'font-size':10,'text-wrap':'ellipsis','text-max-width':'120px','text-valign':'bottom','text-margin-y':4}},
          {selector:'node[kind = "individual"]',style:{'background-color':'#173951',shape:'round-rectangle'}},
          {selector:'node[kind = "evidence"]',style:{'background-color':'#616f82',shape:'diamond'}},
          {selector:'edge',style:{width:1.5,'curve-style':'bezier','line-color':'#7890a0',
            'target-arrow-color':'#7890a0','target-arrow-shape':'triangle'}},
          {selector:'edge[state = "candidate"]',style:{'line-style':'dashed','line-color':'#99652d','target-arrow-color':'#99652d'}},
          {selector:':selected',style:{'overlay-opacity':0.18,'overlay-color':'#0c7667'}},
        ],
      });
      core.current = instance;
      instance.on('tap','node,edge',event => {
        const data = event.target.data();
        setSelected(data.kind ? data.label+' · '+plain(data.kind) : plain(data.relation)+' · '+data.state+
          (data.evidence_version_id?' · Evidence '+data.evidence_version_id:'')+
          (data.delivery_revision_id?' · Delivery '+data.delivery_revision_id:'')+
          (data.registry_revision_id?' · Registry '+data.registry_revision_id:''));
      });
      instance.on('tap',event => {
        if (event.target === instance) setSelected('Select a node or edge to inspect it.');
      });
    }).catch(() => {if (active) setFailed(true);});
    return () => {active=false;core.current?.destroy();core.current=null;};
  },[graph]);
  if (!graph.nodes.length) return <Notice>No traceable nodes in the current selection.</Notice>;
  const nodes = new Map(graph.nodes.map(node => [node.id,node.label]));
  return <>
    <div className="actions graph-tools">
      <Button className="secondary" onClick={() => core.current?.fit(undefined,25)}>Fit graph</Button>
      <Button className="secondary" aria-label="Zoom in" onClick={() => core.current?.zoom((core.current?.zoom() ?? 1)*1.2)}>+</Button>
      <Button className="secondary" aria-label="Zoom out" onClick={() => core.current?.zoom((core.current?.zoom() ?? 1)/1.2)}>−</Button>
    </div>
    {failed ? <Notice variant="error">Graph rendering is unavailable. Use the relationship table below.</Notice> :
      <div className="trace-graph" ref={host} aria-label="Interactive investigation graph"/>}
    <p aria-live="polite">{selected}</p>
    <p>{graph.interpretation} Dashed edges show candidate relationships.</p>
    {graph.truncated && <Notice>The display limit was reached. Select one case or batch to narrow the graph.</Notice>}
    <details><summary>Graph relationships and evidence paths</summary>
      <ul className="record-list">{graph.edges.map(edge => <li key={edge.id}>
        <span>{nodes.get(edge.source)} → {nodes.get(edge.target)}</span>
        <span>{plain(edge.relation)} · {edge.state}</span>
        {edge.evidence_version_id&&<span>Evidence {edge.evidence_version_id}</span>}
        {edge.registry_revision_id&&<span>Registry revision {edge.registry_revision_id}</span>}
        {edge.delivery_revision_id&&<span>Delivery revision {edge.delivery_revision_id}</span>}
      </li>)}</ul>
      {graph.paths?.map((path,index) => <p key={index}>{path.nodes.map(key => nodes.get(key)).join(' → ')}</p>)}
    </details>
  </>;
}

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
  const [params] = useSearchParams();
  const [list,setList] = useState<Investigation[]>([]);
  const [selected,setSelected] = useState(params.get('selected')||'');
  const [integration,setIntegration] = useState<Integration>();
  const [analysis,setAnalysis] = useState<Analysis>();
  const [trace,setTrace] = useState<Graph>();
  const [filtered,setFiltered] = useState<Evidence[]|null>(null);
  const [intake,setIntake] = useState<{id:string;kind:string;case_id:string|null;recorded_at:string}[]>();
  const [view,setView] = useState<'review'|'analysis'>('review');
  const [working,setWorking] = useState(false);
  const [error,setError] = useState('');
  const [status,setStatus] = useState('');
  const [loading,setLoading] = useState(true);
  const csrf = staff?.csrf_token;
  const base = '/investigations/'+selected;
  const meals=integration?.exposures||[];
  const ingredients=meals.flatMap(meal=>meal.recipes.flatMap(recipe=>recipe.ingredients));
  const restaurants=new Map(meals.flatMap(meal=>meal.branch_details?[[meal.branch_details.restaurant_id,meal.branch_details.restaurant_name] as const]:[]));
  const suppliers=new Map(ingredients.flatMap(item=>[...(item.supplier_links||[]),...item.deliveries].map(link=>[link.supplier_id,link.supplier] as const)));

  useEffect(() => {
    api<{items:Investigation[]}>('/investigations').then(data => setList(data.items))
      .catch(failure => setError(failure.message)).finally(() => setLoading(false));
  },[]);
  useEffect(() => {
    let active = true;
    setIntegration(undefined); setAnalysis(undefined); setTrace(undefined); setFiltered(null);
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
    setAnalysis(undefined);setTrace(undefined);setFiltered(null);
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
  async function run(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const parameters = Object.fromEntries(['window_hours','radius_km','symptom_similarity','min_members','lookback_days']
      .map(key => [key,Number(form.get(key))]));
    const kept = String(form.get('study_id')??'').trim();
    await act(async () => {
      setAnalysis(await api<Analysis>(base+'/analysis',json('POST',{...parameters,study_id:kept||undefined}),csrf));
      setTrace(undefined);
    });
  }
  async function traceSeed(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    await act(async () => setTrace(await api<Graph>(base+'/trace?'+new URLSearchParams({[String(values.type)]:String(values.id)}))));
  }
  async function filterEvidence(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    for (const [key,value] of values) if (value) params.set(key,String(value));
    await act(async () => setFiltered((await api<{items:Evidence[]}>(base+'/evidence?'+params)).items));
  }

  return <><Header title="Investigator workspace" lead="Review attributed evidence, evaluate candidate clusters, and inspect supply-chain paths."/>
    {error && <Notice variant="error">{error}</Notice>}{status && <Notice variant="success">{status}</Notice>}
    <div className="work-grid"><Panel><h2>Assigned investigations</h2>
      {loading ? <Notice>Loading assigned investigations…</Notice> : <label>Investigation<select value={selected} disabled={working}
        onChange={event => setSelected(event.target.value)}><option value="">Choose an investigation</option>
        {list.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}
      </select></label>}
      {integration && <><p>{integration.investigation.case_definition}</p>
        <p><Link to={'/workspace/investigations/'+selected+'/hypotheses'}>Compare and save hypotheses →</Link></p>
        <p><Link to={'/workspace/investigations/'+selected+'/reports'}>Recommendations, reports and history →</Link></p></>}
    </Panel><Panel><details><summary>Create an investigation</summary><form onSubmit={create}>
      <label>Investigation title<input name="title" required maxLength={160}/></label>
      <label>Case definition<textarea name="case_definition" required maxLength={1200}/></label>
      <Button disabled={working}>Create investigation</Button>
    </form></details></Panel></div>
    {selected && !integration && !error && <Notice>Loading scoped evidence…</Notice>}
    {integration && <>
      <nav className="actions registry-nav" aria-label="Investigation sections">
        <Button className={view==='review'?'':'secondary'} onClick={() => setView('review')}>Evidence review</Button>
        <Button className={view==='analysis'?'':'secondary'} onClick={() => setView('analysis')}>Candidate detection and tracing</Button>
      </nav>
      {view === 'review' ? <>
        <div className="work-grid">
          <Panel><h2>Evidence and provenance</h2>
            <p>{integration.case_count} reviewed-count case group(s) from {integration.original_case_count} original records.</p>
            <details><summary>Scoped case records</summary><ul className="record-list">{integration.cases?.map(item=><li key={item.id}>
              <strong>Case {item.id.slice(0,8)} · {plain(item.status)}</strong><span>{plain(item.classification)}</span>
              {item.evidence_version_ids.map(id=><a key={id} href={'/api/v1'+base+'/evidence?version_id='+id}>Evidence {id.slice(0,8)}</a>)}
            </li>)}</ul></details>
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
        <Panel><h2>Filter exposure graph</h2><form onSubmit={event=>{
          event.preventDefault();const form=new FormData(event.currentTarget);const query=new URLSearchParams();
          for(const [key,value] of form.entries()) if(value) query.set(key,['start','end'].includes(key)?new Date(String(value)).toISOString():String(value));
          void act(async()=>setTrace(await api<Graph>(base+'/graph?'+query)));
        }}><div className="form-row">
          <label>Restaurant<select name="restaurant_id"><option value="">All</option>{Array.from(restaurants).map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
          <label>Supplier<select name="supplier_id"><option value="">All</option>{Array.from(suppliers).map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
          <label>Ingredient<select name="ingredient_id"><option value="">All</option>{Array.from(new Map(ingredients.map(item=>[item.id,item.name.raw]))).map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
          <label>Exposure from<input type="datetime-local" name="start"/></label><label>Exposure to<input type="datetime-local" name="end"/></label>
        </div><Button disabled={working}>Filter graph</Button></form></Panel>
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
      </> : <>
        <div className="work-grid"><Panel><h2>Candidate detection settings</h2><form onSubmit={run}>
          <div className="form-row">
            <label>Time window (hours)<input name="window_hours" type="number" min={1} max={720} defaultValue={72} required/></label>
            <label>Geographical radius (km)<input name="radius_km" type="number" min={0.1} max={250} step="any" defaultValue={5} required/></label>
            <label>Minimum symptom similarity<input name="symptom_similarity" type="number" min={0.01} max={1} step="any" defaultValue={0.35} required/></label>
            <label>Minimum candidate members<input name="min_members" type="number" min={2} max={40} defaultValue={3} required/></label>
          </div>
          <label>Delivery history window (days)<input name="lookback_days" type="number" min={1} max={180} defaultValue={30} required/></label>
          <label>Reviewed comparison study ID (optional)<input name="study_id"/></label>
          <Button disabled={working}>{working?'Analyzing…':'Find candidate clusters'}</Button>
        </form></Panel><Panel><h2>Trace one case or batch</h2>
          <form onSubmit={traceSeed}><label>Direction<select name="type"><option value="case_id">Backward from case</option>
            <option value="batch_id">Forward from batch</option></select></label>
            <label>Case or batch ID<input name="id" required/></label>
            <Button disabled={working}>Trace supply chain</Button>
          </form>
          {integration.exposures.some(meal=>meal.recipes.length>0) && <details><summary>Observed batch and case IDs</summary>
            <ul className="record-list">{[...new Map(integration.exposures.flatMap(meal=>meal.recipes.flatMap(recipe=>recipe.ingredients.flatMap(ingredient=>
              ingredient.deliveries.filter(delivery=>delivery.batch_id).map(delivery=>[delivery.batch_id,delivery.batch+' · '+delivery.supplier] as const))))).entries()]
              .slice(0,25).map(([batch,label])=><li key={batch}>{label} · {batch}</li>)}</ul>
            <p>Canonical case identifiers are listed in candidate results.</p>
          </details>}
        </Panel></div>
        {(trace||analysis) && <Panel className="advisories"><h2>{trace?'Selected supply-chain trace':'Investigation evidence graph'}</h2>
          <TraceGraph graph={(trace||analysis?.graph)!}/></Panel>}
        {analysis && <div className="work-grid"><Panel><h2>Candidate clusters</h2>
          <p>{analysis.unclustered_case_ids.length} eligible unclustered · {analysis.missing_timing_or_symptoms} without usable timing or symptoms · {analysis.missing_geography} without usable geography</p>
          {!analysis.clusters.length && <Notice>No cluster met the current criteria.</Notice>}
          {analysis.clusters.map(cluster=><details key={cluster.id} className="investigation-detail">
            <summary>{cluster.case_ids.length} cases · {plain(cluster.status)} · {plain(cluster.signal_level)}</summary>
            <p>{local(cluster.earliest_onset)} to {local(cluster.latest_onset)}</p>
            <ul className="record-list">{cluster.case_ids.map(id=><li key={id}>{id}</li>)}</ul>
            <p>Shared signals: {Array.from(new Set(cluster.patterns.map(pattern=>pattern.kind))).join(', ')}</p>
          </details>)}
          <h2>Timing compatibility</h2><p>Scientific catalog {analysis.timing.catalog_version}</p>
          <ul className="record-list">{analysis.timing.exposures.slice(0,30).map(row=><li key={row.exposure_id}>
            {row.lower_hours!==undefined?<strong>{row.lower_hours.toFixed(1)}–{row.upper_hours?.toFixed(1)} hours</strong>:<strong>{plain(row.state)}</strong>}
            {row.references?.length ? <span>{row.references.map(ref=>ref.name).join(', ')} · compare cited ranges in the API</span>:null}
          </li>)}</ul>
        </Panel><Panel><h2>Descriptive epidemiology</h2>
          <p>{analysis.descriptive.case_count} affected case groups among {analysis.descriptive.observed_people} observed people.</p>
          <h3>Onset curve (UTC dates)</h3><CountChart entries={analysis.descriptive.onset_curve_utc} empty="No exact onset days."/>
          <p>{analysis.descriptive.uncertain_onset_day_count} affected cases without a single onset day.</p>
          <h3>Symptoms</h3><CountChart entries={analysis.descriptive.symptom_frequencies} empty="No reported symptom frequencies."/>
          <h3>Food exposures</h3><CountChart entries={analysis.descriptive.food_exposure_frequencies} empty="No named exposures."/>
          {analysis.output_statistics&&<><h3>Restaurant exposures</h3><CountChart entries={analysis.output_statistics.restaurant_exposure_frequencies} empty="No linked restaurants."/>
            <h3>Exposure timeline</h3><CountChart entries={analysis.output_statistics.exposure_timeline} empty="No dated exposures."/>
            <h3>Approximate geographical distribution</h3><GeoDistribution cells={analysis.output_statistics.geography} note={analysis.output_statistics.geography_note}/></>}
          <h3>Comparison study</h3>{analysis.study.state==='computed' ? <p>Odds ratio {text(analysis.study.odds_ratio?.value)} ·
            relative risk {text(analysis.study.relative_risk?.value)} · Fisher p {text(analysis.study.fisher_exact_two_sided_p)}</p>:
            <p>{analysis.study.reason}</p>}
          <h3>Historical baseline</h3><p>{analysis.baseline.reason||('Observed '+analysis.baseline.observed+' · historical mean '+analysis.baseline.historical_mean)}</p>
          <h3>Alternative explanations</h3><ul className="record-list">{analysis.potential_pathways.map(item=><li key={item.type}>
            <strong>{plain(item.type)}</strong><span>{item.basis}</span></li>)}</ul>
        </Panel></div>}
      </>}
    </>}
  </>;
}
