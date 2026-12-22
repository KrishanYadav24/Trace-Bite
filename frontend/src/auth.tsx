import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, ApiError, json } from './api';

export type Staff = {principal_id: string; roles: string[]; active_org_id: string | null; csrf_token: string; is_synthetic: boolean};
type Auth = {
  staff: Staff | null; loading: boolean; serviceError: string;
  login: (username: string, password: string, organisation?: string) => Promise<void>;
  logout: () => Promise<void>;
};
const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({children}: {children: ReactNode}) {
  const [staff, setStaff] = useState<Staff | null>(null);
  const [loading, setLoading] = useState(true);
  const [serviceError, setServiceError] = useState('');
  useEffect(() => {
    api<Staff>('/auth/me').then(setStaff).catch(error => {
      if (!(error instanceof ApiError && [401, 403].includes(error.status))) {
        setServiceError('The account service is temporarily unavailable.');
      }
    }).finally(() => setLoading(false));
  }, []);
  async function login(username: string, password: string, organisation?: string) {
    setStaff(await api<Staff>('/auth/session', json('POST', {username, password, organisation_code: organisation || null})));
    setServiceError('');
  }
  async function logout() {
    try {
      await api('/auth/logout', json('POST', {}), staff?.csrf_token);
    } finally {
      setStaff(null);
    }
  }
  return <AuthContext.Provider value={{staff, loading, serviceError, login, logout}}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('AuthProvider is required.');
  return value;
}
