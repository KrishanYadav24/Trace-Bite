import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Link } from 'react-router-dom';

export function Button({className = '', ...props}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button className={'button ' + className} {...props}/>;
}

export function Action({to, children, secondary = false}: {to: string; children: ReactNode; secondary?: boolean}) {
  return <Link className={'button' + (secondary ? ' secondary' : '')} to={to}>{children}</Link>;
}

export function Header({title, lead}: {title: string; lead?: string}) {
  return <header className="page-heading"><h1>{title}</h1>{lead && <p>{lead}</p>}</header>;
}

export function Panel({children, className = ''}: {children: ReactNode; className?: string}) {
  return <section className={'panel ' + className}>{children}</section>;
}

export function Notice({children, variant = 'info'}: {children: ReactNode; variant?: 'info' | 'error' | 'success'}) {
  return <div className={'notice ' + variant} role={variant === 'error' ? 'alert' : 'status'}>{children}</div>;
}

export function EvidenceLabel({state}: {state: 'verified' | 'suspected' | 'missing' | 'unverified'}) {
  return <span className={'evidence-label ' + state}>{state}</span>;
}
