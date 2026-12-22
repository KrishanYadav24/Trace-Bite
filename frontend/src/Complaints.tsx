import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, json } from './api';
import { Button, Header, Notice, Panel } from './components/ui';

const symptomLabels = ['vomiting','diarrhoea','stomach pain','nausea','fever','other'] as const;
type Position = {latitude: number; longitude: number};
type Site = {id: string; name: string; address: string};
type Result = {branches: Site[]; foods: string[]};
type Receipt = {complaint_id: string; receipt_secret: string; status: string};
type Details = {id: string; status: string; received_at: string; csrf_token: string;
  submitted: {symptoms?: string[] | null; onset?: Approx; exposures?: FormExposure[]; others_ill?: string; additional_info?: string};
  followups: {id: string; prompt: string; answer: string | null}[]};
type Advisory = {title: string; summary: string; source_url: string};
type Approx = {precision: 'day' | 'hour' | 'unknown'; start?: string; timezone?: string};
type FormExposure = {food_text?: string; source_type: string; branch_id?: string; establishment_text?: string; exposure_area?: string; consumed: Approx};
const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

function fromTime(form: FormData, prefix: string): Approx {
  const precision = String(form.get(prefix + '-precision') ?? 'unknown') as Approx['precision'];
  const value = String(form.get(prefix + '-time') ?? '');
  if (precision === 'unknown' || !value) return {precision:'unknown'};
  const start = precision === 'day' ? value + 'T00:00' : value;
  return {precision, start:new Date(start).toISOString(), timezone:timeZone};
}

function ApproxTime({name}: {name: string}) {
  const [precision, setPrecision] = useState<Approx['precision']>('unknown');
  return <div className="form-row">
    <label>Time detail<select name={name + '-precision'} value={precision} onChange={event => setPrecision(event.target.value as Approx['precision'])}>
      <option value="unknown">Unknown</option><option value="day">Approximate date</option><option value="hour">Approximate date and time</option>
    </select></label>
    {precision !== 'unknown' && <label>{precision === 'day' ? 'Date' : 'Local date and time'}<input name={name+'-time'}
      type={precision === 'day' ? 'date' : 'datetime-local'} required/></label>}
  </div>;
}

function ExposureFields({id, number, suggestions, search, remove}: {
  id: number; number: number; suggestions: Result; search: (name: string) => void; remove?: () => void;
}) {
  const prefix = 'exposure-' + id;
  const [source, setSource] = useState('unknown');
  const [query, setQuery] = useState('');
  const [food, setFood] = useState('');
  const [confirmed, setConfirmed] = useState<Site>();
  const canConfirm = ['registered_restaurant','canteen','delivery'].includes(source);
  const branchOptions = confirmed && !suggestions.branches.some(site => site.id === confirmed.id)
    ? [confirmed, ...suggestions.branches] : suggestions.branches;
  return <fieldset className="exposure">
    <legend>Food exposure {number}</legend>
    {remove && <button type="button" className="text-action" onClick={remove}>Remove this exposure</button>}
    <label>3. What food did you consume?
      <input list={prefix + '-food-list'} name={prefix + '-food'} value={food} maxLength={200}
             onChange={event => setFood(event.target.value)} placeholder="Enter a food or leave unknown"/>
    </label>
    <datalist id={prefix + '-food-list'}>{suggestions.foods.map(item => <option key={item} value={item}/>)}</datalist>
    {food.trim().length >= 2 && <button className="text-action" type="button" onClick={() => search(food)}>Find food suggestions</button>}
    <label>4. Where did you get or consume it?
      <select name={prefix + '-source'} value={source} onChange={event => {
        setSource(event.target.value);
        setConfirmed(undefined);
      }}>
        <option value="unknown">Unknown</option><option value="registered_restaurant">Registered restaurant</option>
        <option value="unregistered_restaurant">Restaurant or outlet, manual entry</option>
        <option value="canteen">Canteen</option><option value="street_vendor">Street vendor</option>
        <option value="home">Home-cooked food</option><option value="delivery">Delivery</option><option value="other">Other</option>
      </select></label>
    {canConfirm && <>
      <div className="form-row search-row"><label>Search establishments<input value={query} maxLength={100}
        onChange={event => setQuery(event.target.value)} placeholder="Name or locality"/></label>
        <Button className="secondary" type="button" onClick={() => search(query)}>Search</Button></div>
      <label>Confirm an establishment<select name={prefix + '-branch'} required={source === 'registered_restaurant'}
        value={confirmed?.id ?? ''} onChange={event => setConfirmed(branchOptions.find(site => site.id === event.target.value))}>
        <option value="">Choose a result</option>{branchOptions.map(site =>
          <option value={site.id} key={site.id}>{site.name} · {site.address}</option>)}</select></label>
      <input type="hidden" name={prefix + '-confirmed-name'} value={confirmed?.name ?? ''}/>
      {source === 'registered_restaurant' && <p className="muted">If it is missing, use the manual entry option.</p>}
    </>}
    {source !== 'unknown' && <div className="form-row">
      <label>Establishment or vendor (optional)<input name={prefix + '-establishment'} maxLength={200}/></label>
      <label>Actual exposure locality (optional)<input name={prefix + '-area'} maxLength={200}/></label>
    </div>}
    <div><h3>5. When did you consume the food?</h3><ApproxTime name={prefix + '-consumed'}/></div>
  </fieldset>;
}

function MedicalNote() {
  return <Notice>If you have severe or persistent symptoms, seek medical care. This form is for reporting and does not provide a diagnosis. <a href="https://www.cdc.gov/food-safety/signs-symptoms/index.html">CDC food poisoning guidance</a></Notice>;
}

export function ReportComplaint() {
  const [ids, setIds] = useState([0]);
  const next = useRef(1);
  const csrf = useRef<Promise<string> | null>(null);
  const retry = useRef(crypto.randomUUID());
  const [suggestions, setSuggestions] = useState<Result>({branches:[], foods:[]});
  const [consent, setConsent] = useState<'granted' | 'denied' | null>(null);
  const [position, setPosition] = useState<Position>();
  const [locMessage, setLocMessage] = useState('');
  const [asked, setAsked] = useState(false);
  const [other, setOther] = useState('unknown');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState<Receipt>();

  async function token() {
    csrf.current ??= api<{csrf_token:string}>('/complaint-intake-sessions', json('POST',{}))
      .then(result => result.csrf_token)
      .catch(failure => {csrf.current = null; throw failure;});
    return csrf.current;
  }
  async function search(q: string, hint = position) {
    try {
      setSuggestions(await api<Result>('/complaint-suggestions',json('POST',{q,position:hint}),await token()));
    } catch (failure) { setError((failure as Error).message); }
  }
  function requestLocation() {
    setAsked(true);
    if (!navigator.geolocation) {
      setConsent('denied');
      setLocMessage('Location is unavailable. Search by name or enter the exposure manually.');
      return;
    }
    setLocMessage('Waiting for location permission…');
    navigator.geolocation.getCurrentPosition(location => {
      const hint = {latitude:Math.round(location.coords.latitude * 100) / 100,
                    longitude:Math.round(location.coords.longitude * 100) / 100};
      setConsent('granted');
      setPosition(hint);
      setLocMessage('Approximate location can suggest establishments. Confirm where you actually got the food.');
      void search('',hint);
    }, () => {
      setConsent('denied');
      setLocMessage('Location unavailable or declined. Search by name or use manual entry.');
    }, {enableHighAccuracy:false,maximumAge:0,timeout:8000});
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const symptoms = form.getAll('symptom');
    const exposures = ids.map(id => {
      const field = 'exposure-' + id;
      const get = (key: string) => String(form.get(field + '-' + key) ?? '') || undefined;
      return {
        food_text:get('food'),source_type:get('source') || 'unknown',branch_id:get('branch'),
        establishment_text:get('establishment') || get('confirmed-name'), exposure_area:get('area'),
        consumed:fromTime(form,field+'-consumed'),
      };
    });
    setBusy(true);
    setError('');
    try {
      const data = await api<Receipt>('/complaints', {...json('POST', {
        symptoms:symptoms.length ? symptoms : null,onset:fromTime(form,'onset'),exposures,others_ill:other,
        others_count:other === 'yes' && form.get('others_count') ? Number(form.get('others_count')) : undefined,
        additional_info:String(form.get('additional_info') || '') || undefined,location_consent:consent,device_hint:position,
      }),headers:{'Idempotency-Key':retry.current}},await token());
      setReceipt(data);
      const upload = form.get('receipt_file');
      if (upload instanceof File && upload.size) {
        try {
          const tracking = await api<{csrf_token:string}>('/complaint-receipt-sessions',
            json('POST',{complaint_id:data.complaint_id,receipt_secret:data.receipt_secret}));
          const body = new FormData(); body.set('file',upload);
          await api('/complaints/'+data.complaint_id+'/receipt-upload',{method:'POST',body},tracking.csrf_token);
        } catch (failure) { setError('Your report was saved. The receipt file could not be attached: ' + (failure as Error).message); }
      }
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }
  if (receipt) return <><Header title="Complaint submitted" lead="Save both parts of your receipt to return and track your complaint."/>
    <Panel className="complaint-panel">
      <Notice variant="success">Status: received</Notice>
      {error && <Notice variant="error">{error}</Notice>}
      <dl className="receipt"><dt>Complaint reference</dt><dd>{receipt.complaint_id}</dd>
        <dt>Private receipt key</dt><dd>{receipt.receipt_secret}</dd></dl>
      <Link to="/track">Track complaint →</Link>
    </Panel></>;
  return <><Header title="Report suspected foodborne illness" lead="Most reports take about a minute. You can leave uncertain details unknown."/>
    <Panel className="complaint-panel"><form onSubmit={submit}>
      <MedicalNote/>
      {error && <Notice variant="error">{error}</Notice>}
      <fieldset><legend>1. What symptoms are you experiencing?</legend><div className="check-grid">
        {symptomLabels.map(symptom => <label className="check" key={symptom}><input type="checkbox" name="symptom" value={symptom}/>{symptom}</label>)}
      </div><p className="muted">Leave blank if you are unsure.</p></fieldset>
      <fieldset><legend>2. When did your symptoms begin?</legend><ApproxTime name="onset"/></fieldset>
      <div><Button className="secondary" type="button" onClick={requestLocation} disabled={asked}>Use approximate device location once</Button>
        <p className="muted">Optional. Your current location can suggest places. You confirm the exposure location separately.</p>
        {locMessage && <Notice>{locMessage}</Notice>}
      </div>
      {ids.map((id,index) => <ExposureFields key={id} id={id} number={index+1} suggestions={suggestions}
        search={q => void search(q)} remove={ids.length > 1 ? () => setIds(ids.filter(item => item !== id)) : undefined}/>)}
      <Button type="button" className="secondary" disabled={ids.length >= 10} onClick={() => setIds([...ids,next.current++])}>Add another food exposure</Button>
      <label>6. Did anyone else who ate the same food become ill?
        <select value={other} onChange={event => setOther(event.target.value)}><option value="unknown">Unknown</option><option value="no">No</option><option value="yes">Yes</option></select>
      </label>
      {other === 'yes' && <label>How many others? (optional)<input name="others_count" type="number" min={1} max={10000}/></label>}
      <label>7. Is there anything else you would like to mention? (optional)<textarea name="additional_info" maxLength={1500}/></label>
      <label>Receipt or order record (optional)<input name="receipt_file" type="file" accept=".pdf,.csv,.json,.txt"/></label>
      <Button disabled={busy}>{busy ? 'Submitting…' : 'Submit complaint'}</Button>
    </form></Panel></>;
}

export function TrackComplaint() {
  const [detail,setDetail] = useState<Details>();
  const [advisories,setAdvisories] = useState<Advisory[]>([]);
  const [error,setError] = useState('');
  const [advisoryError,setAdvisoryError] = useState(false);
  const [busy,setBusy] = useState(false);
  useEffect(() => {api<{items:Advisory[]}>('/advisories').then(data => setAdvisories(data.items)).catch(() => setAdvisoryError(true));},[]);
  async function load(id: string) {setDetail(await api<Details>('/complaints/' + id));}
  async function redeem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);setError('');setDetail(undefined);
    try {
      const result = await api<{complaint_id:string}>('/complaint-receipt-sessions',json('POST',Object.fromEntries(form)));
      await load(result.complaint_id);
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }
  async function answer(event: FormEvent<HTMLFormElement>,followup: string) {
    event.preventDefault();
    if (!detail) return;
    const form = new FormData(event.currentTarget);
    setError('');
    try {
      await api('/complaints/'+detail.id+'/follow-ups/'+followup+'/responses',json('POST',Object.fromEntries(form)),detail.csrf_token);
      await load(detail.id);
    } catch (failure) { setError((failure as Error).message); }
  }
  return <><Header title="Track a complaint" lead="Enter the reference and private receipt key from your acknowledgement."/>
    <Panel className="complaint-panel">
      {error && <Notice variant="error">{error}</Notice>}
      {!detail ? <form onSubmit={redeem}>
        <label>Complaint reference ID<input name="complaint_id" autoComplete="off" required/></label>
        <label>Private receipt key<input name="receipt_secret" type="password" autoComplete="off" required/></label>
        <Button disabled={busy}>{busy ? 'Checking…' : 'View complaint'}</Button>
      </form> : <>
        <Notice>Current status: {detail.status.replaceAll('_',' ')}</Notice>
        <h2>Submitted information</h2>
        <p>Symptoms: {detail.submitted.symptoms?.join(', ') || 'Unknown'}</p>
        <p>Onset: {detail.submitted.onset?.start ? new Date(detail.submitted.onset.start).toLocaleString() : 'Unknown'}</p>
        <ul className="record-list">{(detail.submitted.exposures ?? []).map((exposure,index) => <li key={index}>
          <strong>{exposure.food_text || 'Unknown food'}</strong>
          <span>{exposure.establishment_text || exposure.exposure_area || exposure.source_type.replaceAll('_',' ')}</span>
          <span>{exposure.consumed.start ? new Date(exposure.consumed.start).toLocaleString() : 'Unknown consumption time'}</span>
        </li>)}</ul>
        <p>Other people became ill: {detail.submitted.others_ill || 'Unknown'}</p>
        {detail.submitted.additional_info && <p>Additional information: {detail.submitted.additional_info}</p>}
        <h2>Follow-up questions</h2>
        {!detail.followups.length && <p>No follow-up questions at this time.</p>}
        {detail.followups.map(followup => <form key={followup.id} onSubmit={event => void answer(event,followup.id)}>
          <label>{followup.prompt}{followup.answer ? <span>{followup.answer}</span> : <textarea name="answer" maxLength={1000} required/>}</label>
          {!followup.answer && <Button>Send answer</Button>}
        </form>)}
        <Button className="secondary" onClick={() => setDetail(undefined)}>Track another complaint</Button>
      </>}
    </Panel>
    <Panel className="complaint-panel advisories"><h2>Verified public health advisories</h2>
      {advisoryError ? <Notice variant="error">Advisories are unavailable right now.</Notice> :
        advisories.length ? advisories.map(advisory => <article key={advisory.source_url}>
          <h3>{advisory.title}</h3><p>{advisory.summary}</p><a href={advisory.source_url}>Read the authority’s notice</a>
        </article>) : <p>No verified advisories are available.</p>}
    </Panel>
  </>;
}
