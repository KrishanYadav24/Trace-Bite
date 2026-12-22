import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, Header, Notice, Panel } from './components/ui';

type Signal = {reason:string; group:string;points:number;evidence_ids:string[];conflict_ids:string[]};
type Candidate = {
  id:string; key:string; description:string; dimension:string; rank:number; support_level:string;
  relative_evidence_points:number; explanation:string; signals:Signal[]; missing_evidence:string[];
  scientific_reference_ids:string[]; supply_chain_paths:{delivery_revision_id:string; batch_id:string|null}[];
};
export type HypothesisRun = {
  id:string; number:number; created_at:string; reused?:boolean;
  result:{
    outcome:string; ranking_unstable:boolean; leading_source_key:string|null; model_version:string; assumptions?:string[];
    hypotheses:Candidate[]; scientific_references:{id:string;title:string;url:string}[];
    sensitivity:{scenario:string; changed:boolean; leading_candidate_keys:string[]}[];
  };
};
const name = (value:string) => value.replaceAll('_',' ');

export function Hypotheses() {
  const {investigationId} = useParams();
  const {staff} = useAuth();
  const base = '/investigations/'+investigationId+'/hypothesis-runs';
  const [run,setRun] = useState<HypothesisRun>();
  const [history,setHistory] = useState<{id:string;number:number;outcome:string}[]>([]);
  const [status,setStatus] = useState('');
  const [error,setError] = useState('');
  const [pending,setPending] = useState(false);
  const [study,setStudy] = useState('');
  const [compare,setCompare] = useState<string[]>([]);

  async function reload() {
    setHistory((await api<{items:{id:string;number:number;outcome:string}[]}>(base)).items);
  }
  useEffect(() => {
    setRun(undefined);
    reload().catch(failure => setError(failure.message));
  },[base]);
  async function load(value:string) {
    setPending(true);setError('');setStatus('');
    try {
      if (!value) return;
      const selected = value==='create'
        ? await api<HypothesisRun>(base,json('POST',{study_id:study.trim()||undefined}),staff?.csrf_token)
        : await api<HypothesisRun>(base+'/'+value);
      setRun(selected);
      setCompare(selected.result.hypotheses.filter(item=>item.dimension==='source').slice(0,2).map(item=>item.id));
      if (value==='create') {
        setStatus(selected.reused?'This evidence already has a saved analysis.':'Investigation analysis saved.');
        await reload();
      }
    } catch (failure) {setError((failure as Error).message);}
    finally {setPending(false);}
  }
  const references = new Map(run?.result.scientific_references.map(source => [source.id,source]));
  return <>
    <Header title="Competing hypotheses" lead="Compare group-level evidence and review which findings could change the ranking."/>
    {error && <Notice variant="error">{error}</Notice>}{status && <Notice variant="success">{status}</Notice>}
    <div className="work-grid">
      <Panel><h2>Analyze scoped evidence</h2>
        <label>Reviewed comparison study ID (optional)<input value={study} onChange={event=>setStudy(event.target.value)}/></label>
        <Button disabled={pending} onClick={()=>void load('create')}>{pending?'Working…':'Analyze evidence'}</Button>
        <p><Link to="/workspace/investigations">Return to investigations</Link></p>
        <p><Link to={'/workspace/investigations/'+investigationId+'/reports'}>Recommendations, reports and feedback</Link></p>
      </Panel>
      <Panel><h2>Saved analyses</h2>
        <label>Run<select value={run?.id??''} disabled={pending} onChange={event=>void load(event.target.value)}>
          <option value="">Choose an analysis</option>
          {history.map(item=><option key={item.id} value={item.id}>Run {item.number} · {name(item.outcome)}</option>)}
        </select></label>
      </Panel>
    </div>
    {run && <>
      <Panel className="advisories">
        <h2>Run {run.number} · {name(run.result.outcome)}</h2>
        <p>Model {run.result.model_version}. Scores compare evidence support and have no probability interpretation.</p>
        <details><summary>Model assumptions</summary><ul>{run.result.assumptions?.map(item=><li key={item}>{item}</li>)}</ul></details>
        {run.result.ranking_unstable && <Notice>Leading candidates change under at least one illustrative sensitivity test.</Notice>}
        <details><summary>Sensitivity scenarios</summary><ul className="record-list">
          {run.result.sensitivity.map(item=><li key={item.scenario}><strong>{name(item.scenario)}</strong>
            <span>{item.changed?'The ordering of leading candidates changed.':'The leading candidates stayed the same.'}</span>
          </li>)}
        </ul></details>
      </Panel>
      <Panel><h2>Compare competing hypotheses</h2><div className="work-grid">{[0,1].map(index=>{
        const candidate=run.result.hypotheses.find(item=>item.id===compare[index]);
        return <div key={index}><label>Candidate {index+1}<select value={compare[index]||''} onChange={event=>setCompare(previous=>previous.map((value,position)=>position===index?event.target.value:value))}>
          <option value="">Choose candidate</option>{run.result.hypotheses.filter(item=>item.dimension==='source').map(item=><option value={item.id} key={item.id}>{item.description}</option>)}
        </select></label>{candidate&&<><strong>{candidate.relative_evidence_points} ordinal points · {name(candidate.support_level)}</strong><p>{candidate.explanation}</p>
          <h3>Supporting and contradictory evidence</h3><ul>{candidate.signals.map((signal,int)=> <li key={int}>{signal.reason} ({signal.points} points)
            {[...signal.evidence_ids,...signal.conflict_ids].map((id,key)=><p key={key}><a href={'/api/v1/investigations/'+investigationId+'/evidence?version_id='+id}>Evidence {id.slice(0,8)}</a></p>)}
          </li>)}</ul><h3>Missing evidence</h3><ul>{candidate.missing_evidence.map(gap=><li key={gap}>{gap}</li>)}</ul></>}</div>;
      })}</div></Panel>
      <div className="work-grid">{['source','clinical_profile'].map(dimension=><Panel key={dimension}>
        <h2>{dimension==='source'?'Source explanations':'Group-level clinical profiles'}</h2>
        {run.result.hypotheses.filter(item=>item.dimension===dimension).map(item=>
          <details className="investigation-detail" key={item.id}>
            <summary>{item.rank}. {item.description} · {name(item.support_level)}</summary>
            <p>{item.explanation}</p>
            <ul className="record-list">{item.signals.map((signal,index)=><li key={index}><strong>{signal.reason}</strong>
              <span>{name(signal.group)} · {signal.points} relative points</span>
              {signal.evidence_ids.map(id=><a key={id} href={'/api/v1/investigations/'+investigationId+'/evidence?version_id='+id}>Evidence {id.slice(0,8)}</a>)}
              {signal.conflict_ids.map(id=><a key={id} href={'/api/v1/investigations/'+investigationId+'/evidence?version_id='+id}>Contradictory evidence {id.slice(0,8)}</a>)}
            </li>)}</ul>
            {!!item.missing_evidence.length && <><h3>Missing evidence</h3><ul>{item.missing_evidence.map(gap=><li key={gap}>{gap}</li>)}</ul></>}
            {!!item.supply_chain_paths.length && <p>{item.supply_chain_paths.length} candidate supply paths. See the saved analysis for attributed path IDs.</p>}
            <ul>{item.scientific_reference_ids.map(id=>{ const source=references.get(id);return source?<li key={id}>
              <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></li>:null; })}</ul>
          </details>)}
      </Panel>)}</div>
    </>}
  </>;
}
