import { useEffect, useState, type FormEvent } from 'react';
import { api, json } from './api';
import { useAuth } from './auth';
import { Button, EvidenceLabel, Header, Notice, Panel } from './components/ui';

type Row = Record<string, unknown>;
type Choice = {value: string; label: string};
type Field = {name: string; label: string; type?: string; choices?: Choice[]; optional?: boolean; multiple?: boolean};
type Config = {title: string; collection: string; fields: Field[]; path?: string};
type Reference = {id: string; name: string; supplier?: string; code?: string};
const option = (id: string, name: string): Choice => ({value: id, label: name});
const choices = (values: string[]) => values.map(value => option(value, value.replaceAll('_', ' ')));
const string = (row: Row, key: string) => String(row[key] ?? '');
const at = () => new Date().toISOString();

export function OrganisationRegistration() {
  const [step, setStep] = useState(1);
  const [identity, setIdentity] = useState({kind: '', name: ''});
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    if (step === 1) {
      setIdentity({kind: String(values.kind), name: String(values.name)});
      setStep(2);
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result = await api<{id: string}>('/organization-applications', json('POST', {...identity, ...values}));
      setReceipt(result.id);
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }
  return <><Header title="Organisation registration" lead="Request access for a restaurant, supplier, hospital, or laboratory."/>
    <Panel className="narrow">
      {receipt ? <Notice variant="success">Application received for review. Reference <strong>{receipt}</strong>.</Notice> :
        <form key={step} onSubmit={submit}>
          {error && <Notice variant="error">{error}</Notice>}
          <h2>{step === 1 ? 'Organisation identity' : 'Location and contact'}</h2>
          {step === 1 ? <><label>Organisation type<select name="kind" defaultValue={identity.kind} required>
            <option value="">Choose a type</option>{['restaurant','supplier','hospital','laboratory'].map(kind => <option key={kind}>{kind}</option>)}
          </select></label><label>Organisation name<input name="name" defaultValue={identity.name} required maxLength={160}/></label></> :
            <><label>Locality<input name="locality" required maxLength={160}/></label>
              <label>Contact for review<input name="contact" required maxLength={160}/></label>
              <button type="button" onClick={() => setStep(1)}>Back</button></>}
          <Button disabled={busy}>{step === 1 ? 'Continue' : busy ? 'Submitting…' : 'Submit application'}</Button>
        </form>}
    </Panel></>;
}

export function Registry({supplier = false}: {supplier?: boolean}) {
  const {staff} = useAuth();
  const [records, setRecords] = useState<Record<string, Row[]>>({});
  const [options, setOptions] = useState<Record<string, Reference[]>>({});
  const [section, setSection] = useState(0);
  const [edit, setEdit] = useState<Row | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [csv, setCsv] = useState('');
  const [preview, setPreview] = useState<{ready_count: number; errors: {line: number; reason: string}[]} | null>(null);
  const [trace, setTrace] = useState<Row[] | null>(null);
  const csrf = staff?.csrf_token;
  async function reload() {
    const [rows, refs] = await Promise.all([
      api<Record<string, Row[]>>('/registry/records'), api<Record<string, Reference[]>>('/registry/options'),
    ]);
    setRecords(rows);
    setOptions(refs);
  }
  useEffect(() => {
    setBusy(true);
    reload().catch(error => setError(error.message)).finally(() => setBusy(false));
  }, [supplier]);

  const byRow = (collection: string, id: string, label: string) => (records[collection] ?? []).map(row => option(string(row, id), string(row, label)));
  const byRef = (collection: string) => (options[collection] ?? []).map(row => option(row.id, row.supplier ? row.name + ' · ' + row.supplier : row.name));
  const branch = (own = true): Field => ({name: 'branch_id', label: 'Branch', choices: own ? byRow('branches', 'id', 'name') : byRef('branches')});
  const product = (own = false): Field => ({name: 'product_id', label: 'Product', choices: own ? byRow('products', 'id', 'code') : byRef('products')});
  const batch = (own = false): Field => own ? {name: 'batch_id', label: 'Batch', choices: byRow('batches', 'id', 'label'), optional: true}
    : {name: 'batch_id', label: 'Batch reference ID (if known)', optional: true};
  const change: Field[] = [{name: 'effective_from', label: 'Effective from', type: 'datetime-local'}, {name: 'reason', label: 'Reason'}];
  const measure: Field[] = [{name: 'quantity', label: 'Quantity', type: 'number'}, {name: 'unit', label: 'Unit'}];
  const document: Field = {name: 'document', label: supplier ? 'Supporting document' : 'Purchase invoice', type: 'file', optional: true};
  const configs: Config[] = supplier ? [
    {title:'Products', collection:'products', fields:[{name:'code',label:'Product code'},{name:'ingredient_id',label:'Ingredient',choices:byRef('ingredients')},{name:'category',label:'Product category',optional:true},document]},
    {title:'Batches', collection:'batches', fields:[product(true),{name:'label',label:'Batch number'},{name:'origin',label:'Origin',optional:true},{name:'produced_on',label:'Production date',type:'date',optional:true},{name:'expires_on',label:'Expiry date',type:'date',optional:true}]},
    {title:'Deliveries', collection:'deliveries', fields:[{name:'reference_code',label:'Waybill reference'},product(true),batch(true),branch(false),...measure,{name:'delivered_at',label:'Delivery date and time',type:'datetime-local'},...change]},
  ] : [
    {title:'Branches', collection:'branches', fields:[{name:'name',label:'Branch name'},{name:'code',label:'Branch code'},{name:'address',label:'Address'},{name:'latitude',label:'Latitude',type:'number'},{name:'longitude',label:'Longitude',type:'number'}]},
    {title:'Practices and inspections', collection:'assessments', fields:[branch(),{name:'kind',label:'Record type',choices:choices(['hygiene','sanitation','cleanliness','storage','preparation','inspection'])},{name:'observed_at',label:'Observed at',type:'datetime-local'},{name:'summary',label:'Description',type:'textarea'},{name:'cadence',label:'Verification reminder',choices:choices(['weekly','monthly','annual']),optional:true}]},
    {title:'Menu items', collection:'food_items', path:'food-items', fields:[branch(),{name:'name',label:'Menu item'}]},
    {title:'Recipe versions', collection:'recipes', fields:[{name:'food_id',label:'Menu item',choices:byRow('food_items','id','name')},{name:'ingredient_ids',label:'Ingredients',choices:byRef('ingredients'),multiple:true},...change]},
    {title:'Ingredient suppliers', collection:'supplier_links', path:'supplier-links', fields:[branch(),product(),{name:'state',label:'Association state',choices:choices(['active','ended','unverified'])},...change]},
    {title:'Ingredient purchases', collection:'purchases', fields:[branch(),{name:'order_ref',label:'Purchase order reference'},product(),...measure,...change,document]},
    {title:'Delivery receipts', collection:'receipts', path:'restaurant-receipts', fields:[branch(),product(),batch(),{name:'received_at',label:'Received at',type:'datetime-local'},...measure]},
  ];
  const config = configs[section];
  const displayed = records[config.collection] ?? [];
  const due = (records.assessments ?? []).filter(row => row.next_review_at && String(row.next_review_at) <= at());
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const payload: Row = {};
    const collection = config.path ?? config.collection;
    let path = '/registry/' + collection;
    const snapshotEdit = edit;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      for (const field of config.fields) {
        const value = values.get(field.name);
        if (field.type === 'file') {
          if (value instanceof File && value.size) {
            const upload = new FormData();
            upload.set('file', value);
            upload.set('purpose', supplier ? 'supplier_support' : 'purchase');
            payload.document_id = (await api<{id: string}>('/uploads', {method:'POST',body:upload}, csrf)).id;
          }
        } else if (field.multiple) payload[field.name] = values.getAll(field.name);
        else if (value) payload[field.name] = field.type === 'datetime-local' ? new Date(String(value)).toISOString() : value;
      }
      if (collection === 'recipes') {
        path = '/registry/food-items/' + payload.food_id + '/recipes';
        delete payload.food_id;
      }
      if (collection === 'batches') payload.origin_state = payload.origin ? 'known' : 'unknown';
      if (collection === 'deliveries') {
        payload.batch_state = payload.batch_id ? 'known' : 'unknown';
        payload.recipients = [{branch_id:payload.branch_id,quantity:payload.quantity,unit:payload.unit}];
        for (const key of ['branch_id','quantity','unit']) delete payload[key];
      }
      if (snapshotEdit) path += '/' + snapshotEdit.id;
      await api(path, json(snapshotEdit ? 'PATCH' : 'POST', payload), csrf);
      setEdit(null);
      form.reset();
      setMessage('Record saved.');
      await reload();
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }
  async function csvAction(apply: boolean) {
    setBusy(true);
    setError('');
    try {
      const result = await api<{ready_count: number; errors: {line: number; reason: string}[]}>('/registry/csv-import',
        json('POST',{collection:supplier ? 'batches' : 'branches',content:csv,apply}),csrf);
      setPreview(result);
      if (apply && !result.errors.length) { setMessage('CSV records saved.'); setPreview(null); setCsv(''); await reload(); }
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }
  async function traceAction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const params = new URLSearchParams({at: form.get('trace_at') ? new Date(String(form.get('trace_at'))).toISOString() : at()});
    params.set(supplier ? 'batch_id' : 'branch_id', String(form.get('trace_seed')));
    try { setTrace((await api<{matches: Row[]}>('/registry/trace?' + params)).matches); }
    catch (error) { setError((error as Error).message); }
  }
  function label(row: Row) {
    return row.name || row.summary || row.label || row.code || row.reason || row.state || row.id;
  }
  return <><Header title={supplier ? 'Supplier distribution records' : 'Restaurant registration and records'}
    lead="Maintain operational records for your organisation and inspect the dated history."/>
    {error && <Notice variant="error">{error}</Notice>}{message && <Notice variant="success">{message}</Notice>}
    {due.length > 0 && <Notice>{due.length} verification reminder{due.length > 1 ? 's' : ''} due.</Notice>}
    <nav aria-label="Registry steps" className="actions registry-nav">
      {configs.map((item, index) => <Button type="button" key={item.collection} className={section === index ? '' : 'secondary'}
        aria-current={section === index ? 'step' : undefined} onClick={() => {setSection(index);setEdit(null);}}>{item.title}</Button>)}
    </nav>
    <div className="work-grid">
      <Panel><h2>{edit ? 'Edit' : 'Add to'} {config.title.toLowerCase()}</h2>
        <form onSubmit={save} key={config.collection + String(edit?.id ?? '')}>
          {config.fields.map(field => {
            const initial = edit ? string(edit, field.name) : '';
            return <label key={field.name}>{field.label}
              {field.choices ? <select name={field.name} multiple={field.multiple} defaultValue={field.multiple ? [] : initial} required={!field.optional}>
                {!field.multiple && <option value="">Choose…</option>}{field.choices.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
              </select> : field.type === 'textarea' ? <textarea name={field.name} required={!field.optional} defaultValue={initial} maxLength={2000}/>
                : <input name={field.name} type={field.type ?? 'text'} step={field.type === 'number' ? 'any' : undefined}
                    required={!field.optional} defaultValue={field.type === 'file' ? undefined : initial}
                    accept={field.type === 'file' ? '.pdf,.csv,.json,.txt' : undefined}/>}
            </label>;
          })}
          <div className="actions"><Button disabled={busy}>{busy ? 'Working…' : 'Save record'}</Button>
            {edit && <Button type="button" className="secondary" onClick={() => setEdit(null)}>Cancel edit</Button>}</div>
        </form>
      </Panel>
      <Panel><h2>{config.title} history</h2>{displayed.length ? <ul className="record-list">
        {displayed.map((row,index) => <li key={string(row,'id') || index}>
          <strong>{String(label(row))}</strong>
          <span className="muted">{row.revision ? 'Revision ' + row.revision + ' · ' : ''}{String(row.effective_from ?? row.recorded_at ?? '')}</span>
          {typeof row.verification === 'string' && <EvidenceLabel state={row.verification === 'verified' ? 'verified' : 'unverified'}/>}
          {['branches','food_items','products'].includes(config.collection) && <Button className="secondary" onClick={() => setEdit(row)}>Edit</Button>}
        </li>)}
      </ul> : <Notice>{busy ? 'Loading records…' : 'No records in this section.'}</Notice>}</Panel>
    </div>
    <div className="work-grid">
      <Panel><h2>{supplier ? 'Forward batch trace' : 'Backward delivery trace'}</h2>
        <form onSubmit={traceAction}><label>{supplier ? 'Batch' : 'Branch'}<select name="trace_seed" required>
          <option value="">Choose…</option>{byRow(supplier?'batches':'branches','id',supplier?'label':'name').map(item =>
            <option key={item.value} value={item.value}>{item.label}</option>)}
        </select></label><label>Trace date (optional)<input type="datetime-local" name="trace_at"/></label><Button>Run trace</Button></form>
        {trace && (trace.length ? <ul className="record-list">{trace.map((row,index) => <li key={index}><strong>{String(row.branch)}</strong>
          <span>{String(row.batch ?? 'Unknown batch')} · {String(row.origin ?? 'Unknown origin')}</span>
          <span>Possible menu items: {(row.candidate_menu_items as string[]).join(', ') || 'None linked'}</span>
          <EvidenceLabel state="unverified"/><span>Actual batch use has not been verified.</span></li>)}</ul> : <Notice>No trace links were found.</Notice>)}
      </Panel>
      <Panel><h2>Import {supplier ? 'batches' : 'branches'} from CSV</h2>
        <p>Required headings: {supplier ? 'product_id, label. Optional: origin, origin_state, produced_on, expires_on.' : 'code, name, address, latitude, longitude.'}</p>
        <label>Choose CSV or paste rows<input type="file" accept=".csv,text/csv" onChange={event => {
          const file = event.target.files?.[0];
          if (file && file.size <= 200000) void file.text().then(text => {setCsv(text);setPreview(null);});
          else if (file) setError('Choose a CSV that is 200 KB or smaller.');
        }}/><textarea value={csv} onChange={event => {setCsv(event.target.value);setPreview(null);}}/></label>
        <div className="actions"><Button disabled={busy || !csv} onClick={() => void csvAction(false)}>Preview CSV</Button>
          {preview && !preview.errors.length && <Button disabled={busy} onClick={() => void csvAction(true)}>Import {preview.ready_count} rows</Button>}</div>
        {preview && <Notice variant={preview.errors.length ? 'error' : 'info'}>{preview.ready_count} valid row(s).
          {preview.errors.map(item => <div key={item.line}>Line {item.line}: {item.reason}</div>)}</Notice>}
      </Panel>
    </div>
  </>;
}

export function RegistryReview() {
  const {staff} = useAuth();
  const [queue, setQueue] = useState<Row[]>([]);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(true);
  async function refresh() {
    setQueue((await api<{items: Row[]}>('/registry/applications')).items);
  }
  useEffect(() => {refresh().catch(failure => setError(failure.message)).finally(() => setLoading(false));}, []);
  async function submit(event: FormEvent<HTMLFormElement>, id?: string) {
    event.preventDefault();
    setError('');
    setMessage('');
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    if (!values.representative_username) delete values.representative_username;
    try {
      const saved = await api<{organisation_code?: string}>(
        id ? '/registry/applications/' + id : '/registry/provisional-organizations',
        json('POST', values), staff?.csrf_token);
      setMessage(saved.organisation_code ? 'Organisation created. Code ' + saved.organisation_code : 'Registry record saved.');
      form.reset();
      await refresh();
    } catch (failure) { setError((failure as Error).message); }
  }
  return <><Header title="Registry review" lead="Review applications or add provisional restaurants and suppliers."/>
    {error && <Notice variant="error">{error}</Notice>}{message && <Notice variant="success">{message}</Notice>}
    <div className="work-grid"><Panel><h2>Pending applications</h2>
      {queue.length ? <ul className="record-list">{queue.map(row => <li key={String(row.id)}>
        <strong>{String(row.name)}</strong><span>{String(row.kind)} · {String(row.locality)}</span>
        <span>Contact: {String(row.contact)}</span>
        <form onSubmit={event => void submit(event,String(row.id))}>
          <label>Decision<select name="decision"><option value="approve">Approve with an existing account</option><option value="close">Close</option></select></label>
          <label>Representative username<input name="representative_username" placeholder="Required for approval"/></label><Button>Save decision</Button>
        </form>
      </li>)}</ul> : <Notice>{loading ? 'Loading applications…' : 'No pending applications.'}</Notice>}
    </Panel><Panel><h2>Create provisional organisation</h2>
      <form onSubmit={event => void submit(event)}>
        <label>Type<select name="kind"><option value="restaurant">Restaurant</option><option value="supplier">Supplier</option></select></label>
        <label>Name<input name="name" required maxLength={160}/></label>
        <label>Locality<input name="locality" required maxLength={160}/></label>
        <input type="hidden" name="contact" value="Provisional registry entry"/>
        <Button>Create provisional record</Button>
      </form>
    </Panel></div>
  </>;
}
