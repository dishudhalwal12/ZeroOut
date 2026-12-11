import React, { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { Button, Card, ConfirmDialog, ErrorBanner, SuccessBanner } from '../components/UI';

/** Workspace settings: demo dataset reset (System Administrator). */
export const SettingsPage: React.FC = () => {
  const { user } = useAuth();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const handleResetDemo = async () => {
    setActionBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/admin/reset-demo');
      setConfirmOpen(false);
      setSuccess('Simulated dataset reset to deterministic initial seed state (seed=42).');
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">System Settings</h1>
        <p className="text-sm text-[#B4B4BE]">Account profile and demonstration environment controls</p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      <Card className="p-5 space-y-2">
        <h2 className="text-sm font-semibold text-[#F8F8FA]">Active Session Profile</h2>
        <p className="text-sm text-[#B4B4BE]">
          Name: <strong>{user?.full_name}</strong>
        </p>
        <p className="text-sm text-[#B4B4BE]">
          Email: <strong>{user?.email}</strong>
        </p>
        <p className="text-sm text-[#B4B4BE]">
          Role: <strong>{user?.role}</strong>
        </p>
      </Card>

      {user?.role === 'System Administrator' && (
        <Card className="p-5 space-y-3 border-[#8A7B52] bg-[#26220F]">
          <h2 className="text-sm font-semibold text-[#F8F8FA]">Demo Dataset Reset</h2>
          <p className="text-xs text-[#B4B4BE]">
            Restore all 12 facilities, 32 medicines, batches, transfers, and consumption history to the deterministic initial seed state.
          </p>
          <Button variant="danger" aria-label="Reset simulated demo data" onClick={() => setConfirmOpen(true)}>
            <RotateCcw className="w-4 h-4" />
            Reset Simulated Demo Data
          </Button>
        </Card>
      )}

      <ConfirmDialog
        open={confirmOpen}
        title="Reset Simulated Dataset"
        message="This will wipe current demo changes and re-seed the simulated healthcare network dataset. Continue?"
        confirmLabel="Reset Demo Data"
        danger
        busy={actionBusy}
        onConfirm={handleResetDemo}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
};
