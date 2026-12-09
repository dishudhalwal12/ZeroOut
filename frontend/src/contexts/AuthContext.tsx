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
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const USER_CACHE_KEY = 'zeroout_user';

function readCachedUser(): User | null {
  try {
    const raw = localStorage.getItem(USER_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as User;
    return parsed && typeof parsed.id === 'number' ? parsed : null;
  } catch {
    return null;
  }
}

function hasSessionHint(): boolean {
  return (
    typeof document !== 'undefined' &&
    /(?:^|;\s*)zeroout_session=1(?:;|$)/.test(document.cookie)
  );
}

function isUserShape(value: unknown): value is User {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as User).id === 'number' &&
    typeof (value as User).email === 'string'
  );
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const queryClientRef = useRef(createAppQueryClient());
  // Only the non-sensitive profile is cached for instant paint; the
  // httpOnly session cookie is the sole credential and is re-verified
  // against /api/auth/me on mount (refreshing transparently if expired).
  const [user, setUser] = useState<User | null>(() => readCachedUser());
  const [loading, setLoading] = useState<boolean>(
    () => !readCachedUser() && hasSessionHint(),
  );

  useEffect(() => {
    // A cached profile already paints the shell; the httpOnly cookie is
    // verified by the server on every API call (and transparently refreshed
    // by the api interceptor), so /me is only needed to restore a session
    // when no profile was cached but the session hint cookie says a
    // session may exist (e.g. local profile cleared, cookies remain).
    if (readCachedUser() || !hasSessionHint()) {
      setLoading(false);
      return undefined;
    }
    setLoading(true);
    let cancelled = false;
    api
      .get('/api/auth/me')
      .then((res) => {
        if (cancelled) return;
        if (isUserShape(res.data)) {
          setUser(res.data);
          try {
            localStorage.setItem(USER_CACHE_KEY, JSON.stringify(res.data));
          } catch {
            // Storage may be unavailable (private mode); session cookie still works.
          }
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const status =
          typeof err === 'object' && err !== null && 'response' in err
            ? (err as { response?: { status?: number } }).response?.status
            : undefined;
        if (status === 401) {
          setUser(null);
          try {
            localStorage.removeItem(USER_CACHE_KEY);
          } catch {
            // Ignore storage failures.
          }
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = async (email: string, password: string) => {
    const res = await api.post('/api/auth/login', { email, password });
    const userData = res.data?.user as User | undefined;
    if (isUserShape(userData)) {
      setUser(userData);
      try {
        localStorage.setItem(USER_CACHE_KEY, JSON.stringify(userData));
      } catch {
        // Ignore storage failures; the httpOnly cookie carries the session.
      }
    }
  };

  const logout = async () => {
    try {
      await api.post('/api/auth/logout');
    } catch {
      // Local state is cleared regardless; the server cookies are cleared
      // whenever the logout call succeeds.
    } finally {
      setUser(null);
      try {
        localStorage.removeItem(USER_CACHE_KEY);
      } catch {
        // Ignore storage failures.
      }
    }
  };

  return (
    <QueryClientProvider client={queryClientRef.current}>
      <AuthContext.Provider value={{ user, loading, login, logout }}>
        {children}
      </AuthContext.Provider>
    </QueryClientProvider>
  );
};

export function useAuth(): AuthContextType {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
