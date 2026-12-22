import { useEffect, useState, type FormEvent } from 'react';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, Header, Notice, Panel } from './components/ui';

type Profile = {id:string;name:string};
type Source = {id:string;title:string;publisher:string;url:string;published_on:string|null};
type Hit = {id:string;title:string;topic:string;text:string;sources:Source[]};
type SearchResult = {corpus_version:string;mode:string;interpretation:string;items:Hit[]};

export function ScientificReferences() {
  const {staff} = useAuth();
  const [profiles,setProfiles] = useState<Profile[]>([]);
  const [result,setResult] = useState<SearchResult>();
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  useEffect(() => {
    api<{items:Profile[]}>('/knowledge/profiles').then(data => setProfiles(data.items))
      .catch(failure => setError(failure.message));
  },[]);
  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const fields = ['symptoms','foods','laboratory'].reduce<Record<string,string[]>>((data,key) => {
      data[key] = String(form.get(key) || '').split(',').map(value => value.trim()).filter(Boolean);
      return data;
    },{});
    const from = form.get('from'), to = form.get('to');
    setBusy(true);setError('');
    try {
      setResult(await api<SearchResult>('/knowledge/search',json('POST',{
        query:String(form.get('query')||''),agent:String(form.get('agent')||'')||undefined,...fields,
        onset:from !== '' || to !== '' ? {lower_hours:Number(from===''?to:from),upper_hours:Number(to===''?from:to)} : undefined,
      }),staff?.csrf_token));
    } catch (failure) {setError((failure as Error).message);}
    finally {setBusy(false);}
  }
  return <><Header title="Scientific references" lead="Search the local public-health reference catalog using aggregate observations."/>
    {error && <Notice variant="error">{error}</Notice>}
    <div className="work-grid">
      <Panel><h2>Reference search</h2><form onSubmit={search}>
        <label>Search terms<input name="query" maxLength={320}/></label>
        <label>Hazard profile<select name="agent"><option value="">All profiles</option>
          {profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name}</option>)}</select></label>
        <label>Observed symptoms, separated by commas<input name="symptoms" maxLength={300}/></label>
        <label>Foods or ingredients, separated by commas<input name="foods" maxLength={300}/></label>
        <label>General laboratory findings, separated by commas<input name="laboratory" maxLength={300}/></label>
        <div className="form-row">
          <label>Earliest onset after exposure (hours)<input name="from" type="number" min={0} max={8760} step="any"/></label>
          <label>Latest onset after exposure (hours)<input name="to" type="number" min={0} max={8760} step="any"/></label>
        </div>
        <Button disabled={busy}>{busy?'Searching…':'Search references'}</Button>
      </form></Panel>
      <Panel><h2>Reference results</h2>
        {result ? <><Notice>{result.interpretation}</Notice><p>Catalog {result.corpus_version}</p>
          {result.items.length ? <ul className="record-list">{result.items.map(hit => <li key={hit.id}>
            <strong>{hit.title}</strong><span>{hit.text}</span>
            {hit.sources.map(source => <a key={source.id} href={source.url} target="_blank" rel="noreferrer">
              {source.publisher} · {source.title}{source.published_on ? ' ('+source.published_on+')' : ''}
            </a>)}
          </li>)}</ul> : <p>No references match the current search.</p>}</>
          : <p>Search by an observation, hazard, or public-health topic.</p>}
      </Panel>
    </div>
  </>;
}
