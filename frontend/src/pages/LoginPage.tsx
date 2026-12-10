import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { Lock, Mail } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { api, getErrorMessage } from '../services/api';
import { Button, Card, ErrorBanner, ZeroOutMark } from '../components/UI';

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email address'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
});

type LoginForm = z.infer<typeof loginSchema>;

// Server-gated demo sandbox roles: sign-in goes through
// POST /api/auth/demo-login; no passwords exist in the frontend.
// The backend decides which roles are offered via GET /api/auth/session:
// all four outside production, and only facility_manager /
// procurement_officer in production (privileged roles always 403 there).
const DEMO_ROLES = [
  { key: 'network_admin', label: 'Network Admin', email: 'network@zeroout.ai' },
  { key: 'system_admin', label: 'System Admin', email: 'sysadmin@zeroout.ai' },
  { key: 'facility_manager', label: 'Facility A Manager', email: 'manager.a@zeroout.ai' },
  { key: 'procurement_officer', label: 'Procurement Officer', email: 'procurement@zeroout.ai' },
];

export const LoginPage: React.FC = () => {
  const { login, demoLogin } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [demoEnabled, setDemoEnabled] = useState(false);
  const [demoRoles, setDemoRoles] = useState<string[]>([]);
  // Production-scoped demo mode: the session offers only the non-privileged
  // roles, so the privileged admin buttons are hidden (they would 403).
  const scopedDemoOnly =
    demoRoles.length > 0 && !demoRoles.includes('network_admin') && !demoRoles.includes('system_admin');

  useEffect(() => {
    let cancelled = false;
    api
      .get('/api/auth/session')
      .then((res) => {
        if (!cancelled) {
          const roles: string[] = Array.isArray(res.data?.demo_roles) ? res.data.demo_roles : [];
          setDemoRoles(roles);
          setDemoEnabled(roles.length > 0 || res.data?.demo_enabled === true);
        }
      })
      .catch(() => {
        if (!cancelled) { setDemoEnabled(false); setDemoRoles([]); }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (data: LoginForm) => {
    setError(null);
    try {
      await login(data.email, data.password);
      navigate('/');
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const enterDemoRole = async (role: string) => {
    setError(null);
    try {
      await demoLogin(role);
      navigate('/');
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <div className="min-h-screen grid lg:grid-cols-12 bg-[#f7f7f5]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:bg-brand-800 focus:text-white focus:rounded-lg focus:text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
      >
        Skip to main content
      </a>
      <div className="relative hidden flex-col overflow-hidden bg-brand-900 text-white lg:col-span-7 lg:flex">
        <div aria-hidden="true" className="absolute inset-0">
          <div
            className="absolute inset-0"
            style={{
              backgroundImage:
                'linear-gradient(rgba(255,255,255,0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.04) 1px, transparent 1px)',
              backgroundSize: '48px 48px',
            }}
          />
          <div
            className="absolute inset-0"
            style={{
              background:
                'radial-gradient(640px circle at 18% 18%, rgba(20,184,166,0.16), transparent 60%), radial-gradient(520px circle at 85% 90%, rgba(255,255,255,0.08), transparent 55%)',
            }}
          />
        </div>
        <div className="relative z-10 mx-auto flex w-full max-w-xl flex-1 flex-col justify-between px-6 py-12 lg:px-10">
        <div className="flex items-center gap-3">
          <ZeroOutMark className="h-10 w-10 text-white" />
          <div>
            <p className="text-base font-bold leading-tight tracking-[0.22em]">ZEROOUT</p>
            <p className="text-[11px] uppercase tracking-[0.18em] text-slate-300">Supply Intelligence</p>
          </div>
        </div>
        <div className="w-full space-y-8 py-12">
          <div className="space-y-4">
            <p className="text-4xl font-bold leading-tight tracking-tight">
              Prevent Essential Medicine Stockouts Before They Happen.
            </p>
            <p className="max-w-lg text-base leading-relaxed text-slate-300">
              Predictive demand forecasting, FEFO expiry intelligence, and constrained
              redistribution — one calm operating picture for the whole facility network.
            </p>
          </div>
          <div className="divide-y divide-white/10 border-y border-white/10">
            <div className="flex gap-4 py-4">
              <span className="text-xs font-semibold tabular-nums text-accent-300">01</span>
              <div>
                <p className="text-sm font-semibold text-white">Predictive ML Forecasting</p>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-300">
                  Stockout risk projected for every facility-medicine pair.
                </p>
              </div>
            </div>
            <div className="flex gap-4 py-4">
              <span className="text-xs font-semibold tabular-nums text-accent-300">02</span>
              <div>
                <p className="text-sm font-semibold text-white">FEFO Expiry Intelligence</p>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-300">
                  First-expiry-first-out flags batches at risk before they expire.
                </p>
              </div>
            </div>
            <div className="flex gap-4 py-4">
              <span className="text-xs font-semibold tabular-nums text-accent-300">03</span>
              <div>
                <p className="text-sm font-semibold text-white">OR-Tools Redistribution</p>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-300">
                  Constrained transfers that protect donor safety stock.
                </p>
              </div>
            </div>
          </div>
        </div>
        <p className="text-xs tabular-nums text-slate-300">
          Deterministic Seed Network • 12 Facilities • 32 Essential Medicines
        </p>
        </div>
      </div>
      <div className="flex min-h-screen items-center justify-center p-6 sm:p-10 lg:col-span-5 lg:min-h-0">
      <main id="main-content" className="flex w-full max-w-md justify-center">
        <Card className="w-full max-w-md p-8 shadow-xl">
        <div className="flex items-center gap-3 mb-6">
          <ZeroOutMark className="h-10 w-10 text-brand-900" />
          <div>
            <h1 className="text-xl font-bold text-slate-900">ZeroOut</h1>
            <p className="text-xs text-slate-600">
              Predictive Healthcare Medicine Supply Intelligence
            </p>
          </div>
        </div>

        {error && (
          <div className="mb-4">
            <ErrorBanner message={error} onDismiss={() => setError(null)} />
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1" htmlFor="email">
              Email Address
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
              <input
                id="email"
                type="email"
                autoComplete="username"
                {...register('email')}
                className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-xl bg-white/80 focus:ring-2 focus:ring-brand-700 focus:border-brand-700 outline-none"
                placeholder="network@zeroout.ai"
              />
            </div>
            {errors.email && (
              <p className="mt-1 text-xs text-red-600">{errors.email.message}</p>
            )}
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1" htmlFor="password">
              Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                {...register('password')}
                className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-xl bg-white/80 focus:ring-2 focus:ring-brand-700 focus:border-brand-700 outline-none"
                placeholder="••••••••"
              />
            </div>
            {errors.password && (
              <p className="mt-1 text-xs text-red-600">{errors.password.message}</p>
            )}
          </div>

          <Button type="submit" disabled={isSubmitting} className="w-full">
            {isSubmitting ? 'Signing in...' : 'Sign In'}
          </Button>
        </form>

        {demoEnabled && (
        <div className="mt-6 pt-5 border-t border-slate-200">
          <p className="text-xs font-semibold text-slate-600 uppercase tracking-wider mb-2.5">
            Demo Role Sign-In (Simulated Network)
          </p>
          <p className="text-[11px] text-slate-600 mb-2.5">
            {scopedDemoOnly
              ? 'One-click demo sign-in for the simulated network. Privileged admin roles require credentialed login in production.'
              : 'Local development / demo seed only — server-gated sign-in, no passwords stored in the browser.'}
          </p>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ROLES.filter((role) => demoRoles.length === 0 || demoRoles.includes(role.key)).map((role) => (
              <button
                key={role.key}
                type="button"
                onClick={() => void enterDemoRole(role.key)}
                className="text-left px-2.5 py-2 rounded-xl border border-slate-200 bg-white/70 hover:border-brand-700 hover:bg-brand-50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
              >
                <span className="block text-xs font-semibold text-slate-800">{role.label}</span>
                <span className="block text-[10px] text-slate-600 truncate">{role.email}</span>
              </button>
            ))}
          </div>
        </div>
        )}
        </Card>
      </main>
      </div>
    </div>
  );
};
