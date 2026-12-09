import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { FlaskConical, Lock, Mail } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { getErrorMessage } from '../services/api';
import { Button, Card, ErrorBanner } from '../components/UI';

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email address'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
});

type LoginForm = z.infer<typeof loginSchema>;

const DEMO_ACCOUNTS = [
  { label: 'Network Admin', email: 'network@zeroout.ai', pwd: 'ZeroOutNetwork!26' },
  { label: 'System Admin', email: 'sysadmin@zeroout.ai', pwd: 'ZeroOutAdmin!26' },
  { label: 'Facility A Manager', email: 'manager.a@zeroout.ai', pwd: 'ZeroOutFacility!26' },
  { label: 'Procurement Officer', email: 'procurement@zeroout.ai', pwd: 'ZeroOutProcure!26' },
];

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    setValue,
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

  const fillDemo = (email: string, pwd: string) => {
    setValue('email', email);
    setValue('password', pwd);
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-brand-900 via-brand-800 to-slate-900 flex items-center justify-center p-4">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:bg-brand-800 focus:text-white focus:rounded-lg focus:text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
      >
        Skip to main content
      </a>
      <main id="main-content" className="flex w-full max-w-md justify-center">
        <Card className="w-full p-8 shadow-xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-brand-800 text-white flex items-center justify-center">
            <FlaskConical className="w-6 h-6" />
          </div>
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
                className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg focus:ring-2 focus:ring-brand-700 focus:border-brand-700 outline-none"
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
                className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg focus:ring-2 focus:ring-brand-700 focus:border-brand-700 outline-none"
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

        <div className="mt-6 pt-5 border-t border-slate-200">
          <p className="text-xs font-semibold text-slate-600 uppercase tracking-wider mb-2.5">
            Demo Role Quick-Fill (Simulated Network)
          </p>
          <p className="text-[11px] text-slate-600 mb-2.5">
            Local Development / Demo Seed Only (disabled in production)
          </p>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                onClick={() => fillDemo(acc.email, acc.pwd)}
                className="text-left px-2.5 py-2 rounded-lg border border-slate-200 hover:border-brand-600 hover:bg-brand-50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
              >
                <span className="block text-xs font-semibold text-slate-800">{acc.label}</span>
                <span className="block text-[10px] text-slate-600 truncate">{acc.email}</span>
              </button>
            ))}
          </div>
        </div>
        </Card>
      </main>
    </div>
  );
};
