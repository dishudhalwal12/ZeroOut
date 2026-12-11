import React, { useState } from 'react';
import { Lock } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { api, getErrorMessage } from '../services/api';
import { Button, Card, ErrorBanner, ZeroOutMark } from './UI';

/**
 * Forced password-change gate: intercepts each authenticated user whose
 * account has must_change_password=true (API-created users, bootstrap
 * admin) and unlocks the app only after a successful password change.
 * The backend enforces the same rule (403 on all non-exempt routes).
 */
export const ChangePasswordGate: React.FC = () => {
  const { user, logout, setSessionUser } = useAuth();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const onSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.post('/api/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      const updated = res.data as typeof user;
      if (updated && typeof updated.id === 'number') {
        setSessionUser(updated);
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#0B0B0D] p-6">
      <main className="w-full max-w-md">
        <Card className="w-full max-w-md p-8 shadow-xl">
          <div className="flex items-center gap-3 mb-2">
            <ZeroOutMark className="h-10 w-10 text-[#C7B8EA]" />
            <h1 className="text-xl font-bold text-[#F8F8FA]">Change your password</h1>
          </div>
          <p className="text-sm text-[#B4B4BE] mb-6">
            {user ? `${user.email} must set a new password before continuing.` : 'Set a new password to continue.'}
          </p>

          {error && (
            <div className="mb-4">
              <ErrorBanner id="change-password-error" message={error} onDismiss={() => setError(null)} />
            </div>
          )}

          <form onSubmit={onSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-[#E4E4EA] mb-1" htmlFor="gate-current-password">
                Current Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
                <input
                  id="gate-current-password"
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? 'change-password-error' : undefined}
                  type="password"
                  autoComplete="current-password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-xl bg-[#1B1B1F] focus:ring-2 focus:ring-[#C7B8EA] focus:border-[#C7B8EA] outline-none"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#E4E4EA] mb-1" htmlFor="gate-new-password">
                New Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
                <input
                  id="gate-new-password"
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? 'change-password-error' : undefined}
                  type="password"
                  autoComplete="new-password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-xl bg-[#1B1B1F] focus:ring-2 focus:ring-[#C7B8EA] focus:border-[#C7B8EA] outline-none"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#E4E4EA] mb-1" htmlFor="gate-confirm-password">
                Confirm New Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
                <input
                  id="gate-confirm-password"
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? 'change-password-error' : undefined}
                  type="password"
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-xl bg-[#1B1B1F] focus:ring-2 focus:ring-[#C7B8EA] focus:border-[#C7B8EA] outline-none"
                />
              </div>
            </div>
            <Button type="submit" disabled={submitting} className="w-full">
              {submitting ? 'Updating...' : 'Update Password'}
            </Button>
          </form>

          <button
            type="button"
            onClick={() => void logout()}
            className="mt-4 w-full text-center text-xs font-semibold text-[#B4B4BE] hover:#F8F8FA focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] rounded"
          >
            Sign out instead
          </button>
        </Card>
      </main>
    </div>
  );
};
