import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth';
import { About, Landing, Login, Pending, Privacy, Protected, Workspace } from './Pages';
import { OrganisationRegistration, Registry, RegistryReview } from './Registry';
import { ReportComplaint, TrackComplaint } from './Complaints';
import { ProfessionalCenter } from './Professional';
import { ScientificReferences } from './Knowledge';
import { Investigations } from './Investigations';
import { Hypotheses } from './Hypotheses';
import { ReportWorkflow, ReportInbox } from './ReportWorkflow';
import { InvestigatorOverview } from './Overview';
import './styles.css';

function Shell() {
  const {staff, logout} = useAuth();
  return <>
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header"><div className="container bar">
      <Link className="brand" to="/"><span className="brand-icon" aria-hidden="true">+</span> TraceBite</Link>
      <nav aria-label="Main"><Link to="/report">Report illness</Link><Link to="/track">Track complaint</Link>
        {staff ? <><Link to="/workspace">Workspace</Link>
          <button className="sign-in" onClick={() => void logout().catch(() => {})}>Sign out</button></>
          : <Link className="sign-in" to="/login">Staff sign in</Link>}
      </nav>
    </div></header>
    <main id="main" className="container content">
      <Routes>
        <Route path="/" element={<Landing/>}/>
        <Route path="/report" element={<ReportComplaint/>}/>
        <Route path="/track" element={<TrackComplaint/>}/>
        <Route path="/organizations/register" element={<OrganisationRegistration/>}/>
        <Route path="/login" element={<Login/>}/>
        <Route path="/privacy" element={<Privacy/>}/>
        <Route path="/about" element={<About/>}/>
        <Route path="/workspace" element={<Protected><Workspace/></Protected>}/>
        <Route path="/workspace/restaurant" element={<Protected roles={['restaurant_representative']}><Registry/></Protected>}/>
        <Route path="/workspace/supplier" element={<Protected roles={['supplier_representative']}><Registry supplier/></Protected>}/>
        <Route path="/workspace/hospital" element={<Protected roles={['hospital_representative']}><ProfessionalCenter kind="hospital"/></Protected>}/>
        <Route path="/workspace/laboratory" element={<Protected roles={['laboratory_representative']}><ProfessionalCenter kind="laboratory"/></Protected>}/>
        <Route path="/workspace/evidence-review" element={<Protected roles={['investigator','reviewer']}><ProfessionalCenter/></Protected>}/>
        <Route path="/workspace/scientific-references" element={<Protected roles={['investigator','reviewer']}><ScientificReferences/></Protected>}/>
        <Route path="/workspace/investigations" element={<Protected roles={['investigator','reviewer']}><Investigations/></Protected>}/>
        <Route path="/workspace/overview" element={<Protected roles={['investigator','reviewer']}><InvestigatorOverview/></Protected>}/>
        <Route path="/workspace/investigations/:investigationId/hypotheses" element={<Protected roles={['investigator','reviewer']}><Hypotheses/></Protected>}/>
        <Route path="/workspace/investigations/:investigationId/reports" element={<Protected roles={['investigator','reviewer']}><ReportWorkflow/></Protected>}/>
        <Route path="/workspace/registry-review" element={<Protected roles={['investigator','administrator','reviewer']}><RegistryReview/></Protected>}/>
        <Route path="/workspace/inbox" element={<Protected roles={['simulated_reviewer']}><ReportInbox/></Protected>}/>
        <Route path="*" element={<Pending title="Page not found" text="Use the navigation to return to the project."/ >}/>
      </Routes>
    </main>
    <footer><div className="container bar"><span>TraceBite · Team 59 academic prototype</span>
      <nav aria-label="Footer"><Link to="/privacy">Privacy and data use</Link><Link to="/about">About</Link></nav></div></footer>
  </>;
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><AuthProvider><Shell/></AuthProvider></BrowserRouter>);
