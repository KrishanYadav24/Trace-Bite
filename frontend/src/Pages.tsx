import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { api } from './api';
import { useAuth } from './auth';
import { Action, Button, Header, Notice, Panel } from './components/ui';

export function Landing() {
  return <>
    <section className="hero">
      <div className="hero-copy">
        <p className="kicker">TEAM 59 / ACADEMIC PROTOTYPE</p>
        <h1>Foodborne Outbreak<br className="desktop-break"/> Investigator</h1>
        <p>Report suspected foodborne illness and help investigators connect accounts of symptoms, meals, and food supply records.</p>
        <div className="actions"><Action to="/report">Report an illness <span aria-hidden="true">↗</span></Action>
          <Action to="/track" secondary>Track a complaint</Action></div>
      </div>
      <aside className="hero-note" aria-label="Reporting process">
        <h2>What happens to a report?</h2>
        <ol><li><strong>Submit your account</strong><span>Share what you remember about symptoms and meals.</span></li>
          <li><strong>Save your receipt</strong><span>Use it to return securely and see any follow-up.</span></li>
          <li><strong>Evidence review</strong><span>Investigators assess patterns and record uncertainty.</span></li></ol>
      </aside>
    </section>
    <section className="section-intro"><h2>For participating organisations</h2>
      <p>Use your organisation workspace to maintain records or submit evidence for review.</p></section>
    <div className="tile-grid">
      <Panel><h3>Restaurants and suppliers</h3><p>Maintain menus, ingredients, batches, and distribution records.</p><Link to="/organizations/register">Organisation registration →</Link></Panel>
      <Panel><h3>Hospitals and laboratories</h3><p>Submit synthetic clinical and laboratory evidence in an authorised workspace.</p><Link to="/login">Sign in →</Link></Panel>
      <Panel><h3>Investigation teams</h3><p>Review linked evidence and track investigation status within the prototype.</p><Link to="/about">About this project →</Link></Panel>
    </div>
  </>;
}

export function Pending({title, text}: {title: string; text: string}) {
  return <><Header title={title}/><Panel><Notice>{text}</Notice></Panel></>;
}

export function Privacy() {
  return <><Header title="Privacy and data use" lead="Participation in this academic prototype is voluntary."/>
    <Panel className="prose-panel"><h2>What to share</h2><p>Use fictional information during the academic demonstration. Avoid names, addresses of individuals, and confidential medical materials in submissions.</p>
      <h2>Location</h2><p>You can choose one-time approximate location assistance. The place where you ate or obtained the food is recorded separately.</p>
      <h2>Access</h2><p>Staff access is scoped to a role and organisation. Keep complaint receipts private because they provide access to your submission.</p></Panel></>;
}

export function About() {
  return <><Header title="About TraceBite" lead="Foodborne Outbreak Investigator is an academic prototype created by Team 59."/>
    <Panel className="prose-panel"><h2>Purpose</h2><p>The platform brings together reported illness, supply records, and professional evidence for investigation. Human reviewers evaluate what the evidence supports.</p>
      <h2>Academic simulation</h2><p>Government report delivery uses a simulated reviewer workspace. Team 59 has no government affiliation.</p></Panel></>;
}

export function Login() {
  const {login, staff, serviceError} = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  if (staff) return <Navigate to="/workspace" replace/>;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      await login(String(fields.get('username')), String(fields.get('password')), String(fields.get('organisation')));
      navigate('/workspace');
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <><Header title="Staff sign in" lead="Access your organisation or investigation workspace."/>
    <Panel className="narrow"><form onSubmit={submit}>
      {(error || serviceError) && <Notice variant="error">{error || serviceError}</Notice>}
      <label>Username<input name="username" autoComplete="username" required maxLength={120}/></label>
      <label>Password<input name="password" autoComplete="current-password" type="password" required maxLength={250}/></label>
      <label>Organisation code <span className="muted">(optional)</span><input name="organisation" maxLength={80}/></label>
      <Button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
    </form></Panel></>;
}

const workspaces: Record<string, {title: string; path: string}> = {
  restaurant_representative: {title: 'Restaurant records', path: '/workspace/restaurant'},
  supplier_representative: {title: 'Supplier distribution records', path: '/workspace/supplier'},
  hospital_representative: {title: 'Hospital report submission', path: '/workspace/hospital'},
  laboratory_representative: {title: 'Laboratory report submission', path: '/workspace/laboratory'},
  investigator: {title: 'Investigator workspace', path: '/workspace/investigations'},
  administrator: {title: 'Investigator workspace', path: '/workspace/investigations'},
  reviewer: {title: 'Investigator workspace', path: '/workspace/investigations'},
  simulated_reviewer: {title: 'Simulated Government Reviewer (Academic)', path: '/workspace/inbox'},
};

export function Protected({roles, children}: {roles?: string[]; children: ReactNode}) {
  const {staff, loading, serviceError} = useAuth();
  if (loading) return <Notice>Verifying sign-in…</Notice>;
  if (!staff && serviceError) return <Notice variant="error">{serviceError}</Notice>;
  if (!staff) return <Navigate to="/login" replace/>;
  if (roles && !staff.roles.some(role => roles.includes(role))) return <Notice variant="error">This workspace is outside your access scope.</Notice>;
  return <>{children}</>;
}

export function Workspace() {
  const {staff} = useAuth();
  const [organisation, setOrganisation] = useState<string | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    api<{organisation: {name: string} | null}>('/workspace')
      .then(data => setOrganisation(data.organisation?.name || 'Platform staff'))
      .catch(failure => setError(failure.message));
  }, []);
  const available = new Map(staff?.roles.flatMap(role => workspaces[role] ? [[workspaces[role].path, workspaces[role]] as const] : []));
  return <><Header title="Your workspace" lead={organisation || 'Organisation access'}/>
    {error && <Notice variant="error">{error}</Notice>}
    {!error && !organisation && <Notice>Loading workspace…</Notice>}
    {staff?.is_synthetic && <p className="kicker">SYNTHETIC DEMO ACCOUNT</p>}
    <div className="tile-grid">{Array.from(available.values()).map(area =>
      <Panel key={area.path}><h2>{area.title}</h2><Link to={area.path}>Open workspace →</Link>
        {area.path === '/workspace/investigations' && <div><Link to="/workspace/registry-review">Registry review →</Link></div>}
      </Panel>)}</div>
    {available.size === 0 && <Notice>Your account has no active workspace.</Notice>}
  </>;
}

export function UploadStage({kind}: {kind: 'hospital' | 'laboratory'}) {
  const {staff} = useAuth();
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    form.set('purpose', kind);
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const saved = await api<{id: string}>('/uploads', {method: 'POST', body: form}, staff?.csrf_token);
      setMessage('Document stored privately. Upload ID ' + saved.id);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <><Header title={kind === 'hospital' ? 'Hospital report submission' : 'Laboratory report submission'}/>
    <Panel className="narrow"><form onSubmit={submit}>
      <Notice>Private staging is available for synthetic documents. Extraction and review are pending.</Notice>
      {error && <Notice variant="error">{error}</Notice>}{message && <Notice variant="success">{message}</Notice>}
      <label>Synthetic report<input name="file" type="file" accept=".pdf,.csv,.json,.txt" required/></label>
      <Button disabled={busy}>{busy ? 'Uploading…' : 'Stage document'}</Button>
    </form></Panel></>;
}
