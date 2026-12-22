import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from './api';
import { Header, Notice, Panel } from './components/ui';

type Overview = {
  scope:string;reported_people:number;verified_symptomatic_people:number;complaints:number;hospital:number;laboratory:number;
  candidate:number;active:number;awaiting_evidence:number;limitations:string;
  recent:{id:string;title:string;status:string;updated_at:string}[];
};

export function InvestigatorOverview() {
  const [data,setData]=useState<Overview>();
  const [error,setError]=useState('');
  useEffect(()=>{api<Overview>('/investigator/overview').then(setData).catch(failure=>setError(failure.message));},[]);
  const counts = data ? [
    ['Reported individuals',data.reported_people,'Pseudonymous persons and reviewed merges'],
    ['Verified symptomatic individuals',data.verified_symptomatic_people,'Verified evidence; suspected illness'],
    ['Incoming complaints',data.complaints,'Original submissions'],
    ['Hospital submissions',data.hospital,'Original professional records'],
    ['Laboratory submissions',data.laboratory,'Original professional records'],
    ['Candidate investigations',data.candidate,'Awaiting investigation'],
    ['Active investigations',data.active,'Open investigations'],
    ['Awaiting evidence',data.awaiting_evidence,'Open requests or pending feedback'],
  ] as const : [];
  return <><Header title="Investigator overview" lead="Monitor submitted evidence, candidate investigations and outstanding requests."/>
    <div className="actions"><Link className="button" to="/workspace/investigations">Open investigation workspace</Link>
      <Link to="/workspace/evidence-review">Professional review</Link><Link to="/workspace/scientific-references">Scientific references</Link></div>
    {error&&<Notice variant="error">{error}</Notice>}{!data&&!error&&<Notice>Loading authorised evidence counts…</Notice>}
    {data&&<><p className="muted">Scope: {data.scope}</p>
      <div className="overview-grid">{counts.map(([title,value,detail])=><Panel key={title}>
        <h2>{title}</h2><strong className="overview-number">{value.toLocaleString()}</strong><p>{detail}</p>
      </Panel>)}</div>
      <Notice>{data.limitations} External outbreak confirmation is unavailable.</Notice>
      <Panel><h2>Recently updated investigations</h2>
        {data.recent.length?<ul className="record-list">{data.recent.map(row=><li key={row.id}>
          <Link to={'/workspace/investigations?selected='+row.id}>{row.title}</Link><span>{row.status} · {new Date(row.updated_at).toLocaleString()}</span>
          <Link to={'/workspace/investigations/'+row.id+'/reports'}>Report history and actions</Link>
        </li>)}</ul>:<p>No assigned investigations.</p>}
      </Panel>
    </>}
  </>;
}

export function CountChart({entries,empty}:{entries:Record<string,number>;empty:string}) {
  const rows=Object.entries(entries);
  const max=Math.max(1,...rows.map(([,value])=>value));
  return rows.length?<div className="count-chart" role="list">
    {rows.map(([name,value])=><div className="chart-row" role="listitem" key={name}>
      <span>{name}</span><div className="chart-track"><div className="chart-bar" style={{width:(100*value/max)+'%'}}/></div><strong>{value}</strong>
    </div>)}
  </div>:<p>{empty}</p>;
}

export function GeoDistribution({cells,note}:{cells:{latitude:number;longitude:number;case_groups:number}[];note:string}) {
  if (!cells.length) return <><p>No geographical cells meet the disclosure threshold.</p><p>{note}</p></>;
  const minX=Math.min(...cells.map(cell=>cell.longitude));const maxX=Math.max(...cells.map(cell=>cell.longitude));
  const minY=Math.min(...cells.map(cell=>cell.latitude));const maxY=Math.max(...cells.map(cell=>cell.latitude));
  const position=(value:number,min:number,max:number)=>min===max?50:10+80*(value-min)/(max-min);
  return <><div className="geo-plot" aria-label="Approximate exposure locations, longitude horizontally and latitude vertically">
    {cells.map(cell=><button type="button" className="geo-point" key={cell.latitude+':'+cell.longitude}
      style={{left:position(cell.longitude,minX,maxX)+'%',bottom:position(cell.latitude,minY,maxY)+'%'}}
      title={cell.latitude.toFixed(1)+', '+cell.longitude.toFixed(1)+' · '+cell.case_groups+' affected groups'}
      aria-label={cell.latitude.toFixed(1)+', '+cell.longitude.toFixed(1)+': '+cell.case_groups+' affected groups'}>{cell.case_groups}</button>)}
  </div><ul className="record-list">{cells.map(cell=><li key={cell.latitude+':'+cell.longitude}>
    {cell.latitude.toFixed(1)}, {cell.longitude.toFixed(1)} · {cell.case_groups} affected groups</li>)}</ul><p>{note}</p></>;
}
