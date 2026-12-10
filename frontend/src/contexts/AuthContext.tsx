import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { QueryClientProvider } from '@tanstack/react-query';
import { api } from '../services/api';
import { createAppQueryClient } from '../hooks/useQueryResource';

export interface User {
  id: number;
  full_name: string;
  email: string;
  role: string;
  facility_id: number | null;
  is_active: boolean;
  must_change_password?: boolean;
}

interface AuthContextType {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  demoLogin: (role: string) => Promise<void>;
  logout: () => Promise<void>;
  setSessionUser: (user: User) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function isUserShape(value: unknown): value is User {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as User).id === 'number' &&
    typeof (value as User).email === 'string'
  );
}

interface AuthProviderProps {
  children: React.ReactNode;
  /** Test/storybook seam: seed the in-memory user synchronously (skips the probe). */
  initialUser?: User | null;
}

/**
 * Auth state is memory-only: the httpOnly cookie is the sole credential and
 * the user profile is hydrated from GET /api/auth/session on mount.
 * Nothing session-related is persisted to Web Storage.
 */
/** In-memory auth state hydrated from the httpOnly-cookie session probe. */
export const AuthProvider: React.FC<AuthProviderProps> = ({ children, initialUser }) => {
  const queryClientRef = useRef(createAppQueryClient());
  const [user, setUser] = useState<User | null>(initialUser ?? null);
  const [loading, setLoading] = useState<boolean>(initialUser === undefined);

  const setSessionUser = (userData: User): void => {
    setUser(userData);
  };

  useEffect(() => {
    if (initialUser !== undefined) return undefined;
    let cancelled = false;
    api
      .get('/api/auth/session')
      .then((res) => {
        if (cancelled) return;
        const payload = res.data as { authenticated?: boolean; user?: User } | undefined;
        if (payload?.authenticated && isUserShape(payload.user)) {
          setSessionUser(payload.user);
        }
      })
      .catch(() => {
        if (cancelled) return;
        setUser(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [initialUser]);

  const login = async (email: string, password: string) => {
    const res = await api.post('/api/auth/login', { email, password });
    const userData = res.data?.user as User | undefined;
    if (isUserShape(userData)) {
      setSessionUser(userData);
    }
  };

  const demoLogin = async (role: string) => {
    const res = await api.post('/api/auth/demo-login', { role });
    const userData = res.data?.user as User | undefined;
    if (isUserShape(userData)) {
      setSessionUser(userData);
    }
  };

  const logout = async () => {
    // Server cookies are cleared whenever the logout call succeeds; local
    // state is cleared regardless of the outcome.
    await api.post('/api/auth/logout').catch(() => undefined);
    setUser(null);
  };

  return (
    <QueryClientProvider client={queryClientRef.current}>
      <AuthContext.Provider value={{ user, loading, login, demoLogin, logout, setSessionUser }}>
        {children}
      </AuthContext.Provider>
    </QueryClientProvider>
  );
};

/** Access the auth context (throws when rendered outside AuthProvider). */
export function useAuth(): AuthContextType {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
