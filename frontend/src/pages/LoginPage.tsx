import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { Lock, Mail } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { api, getErrorMessage } from '../services/api';
import { Button, Card, ErrorBanner, ZeroOutMark } from '../components/UI';
import { DemoAccessPanel } from '../components/login/DemoAccessPanel';
import { LoginHeroPanel } from '../components/login/LoginHeroPanel';

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email address'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
});

type LoginForm = z.infer<typeof loginSchema>;

/** Sign-in page: credentialed login plus server-gated one-click demo roles. */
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
    <div className="min-h-screen grid lg:grid-cols-12 bg-[#0B0B0D]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:bg-[#C7B8EA] focus:text-[#0D0D10] focus:rounded-lg focus:text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] focus-visible:ring-offset-[#09090B]"
      >
        Skip to main content
      </a>
      <LoginHeroPanel />
      <div className="flex min-h-screen items-center justify-center p-6 sm:p-10 lg:col-span-5 lg:min-h-0">
      <main id="main-content" className="flex w-full max-w-md justify-center">
        <Card className="w-full max-w-md p-8 shadow-xl">
        <div className="flex items-center gap-3 mb-6">
          <ZeroOutMark className="h-10 w-10 text-[#C7B8EA]" />
          <div>
            <h1 className="text-xl font-bold text-[#F8F8FA]">ZeroOut</h1>
            <p className="text-xs text-[#B4B4BE]">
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
            <label className="block text-xs font-semibold text-[#E4E4EA] mb-1" htmlFor="email">
              Email Address
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
              <input
                id="email"
                type="email"
                autoComplete="username"
                aria-invalid={Boolean(errors.email)}
                aria-describedby={errors.email ? 'email-error' : undefined}
                {...register('email')}
                className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-xl bg-[#1B1B1F] focus:ring-2 focus:ring-[#C7B8EA] focus:border-[#C7B8EA] outline-none"
                placeholder="network@zeroout.ai"
              />
            </div>
            {errors.email && (
              <p id="email-error" role="alert" className="mt-1 text-xs text-[#FF8A80]">{errors.email.message}</p>
            )}
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#E4E4EA] mb-1" htmlFor="password">
              Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                aria-invalid={Boolean(errors.password)}
                aria-describedby={errors.password ? 'password-error' : undefined}
                {...register('password')}
                className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-xl bg-[#1B1B1F] focus:ring-2 focus:ring-[#C7B8EA] focus:border-[#C7B8EA] outline-none"
                placeholder="••••••••"
              />
            </div>
            {errors.password && (
              <p id="password-error" role="alert" className="mt-1 text-xs text-[#FF8A80]">{errors.password.message}</p>
            )}
          </div>

          <Button type="submit" disabled={isSubmitting} className="w-full">
            {isSubmitting ? 'Signing in...' : 'Sign In'}
          </Button>
        </form>

        {demoEnabled && (
          <DemoAccessPanel
            demoRoles={demoRoles}
            scopedDemoOnly={scopedDemoOnly}
            onDemoLogin={(role) => void enterDemoRole(role)}
          />
        )}
        </Card>
      </main>
      </div>
    </div>
  );
};
