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
  // httpOnly session cookie is the sole credential (no JS-readable auth
  // cookies exist). When no profile is cached, GET /api/auth/session
  // (always HTTP 200) restores the session without noisy 401s on /login.
  const [user, setUser] = useState<User | null>(() => readCachedUser());
  const [loading, setLoading] = useState<boolean>(() => !readCachedUser());

  const setSessionUser = (userData: User): void => {
    setUser(userData);
    try {
      localStorage.setItem(USER_CACHE_KEY, JSON.stringify(userData));
    } catch {
      // Storage may be unavailable (private mode); session cookie still works.
    }
  };

  useEffect(() => {
    // A cached profile already paints the shell and is verified by the
    // server on every API call; the session probe is only needed to
    // restore a session when no profile was cached (cookies remain).
    if (readCachedUser()) {
      setLoading(false);
      return undefined;
    }
    setLoading(true);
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
  }, []);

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
      <AuthContext.Provider value={{ user, loading, login, demoLogin, logout, setSessionUser }}>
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
