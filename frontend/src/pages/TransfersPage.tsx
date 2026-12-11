import React, { useCallback, useState } from 'react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { useAuth } from '../contexts/AuthContext';
import {
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from '../components/UI';
import { TransfersTable } from '../components/transfers/TransfersTable';
import type { Transfer, TransferActionRequest } from '../components/transfers/TransfersTable';

/** Transfer management: human-in-the-loop approve/dispatch/receive workflow. */
export const TransfersPage: React.FC = () => {
  const { user } = useAuth();
  const [statusFilter, setStatusFilter] = useState('');
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState<TransferActionRequest | null>(null);

  const canApprove =
    user?.role === 'System Administrator' || user?.role === 'Network Administrator';

  const transfersQuery = useQueryResource<Transfer[]>(
    ['transfers', statusFilter],
    async (signal) => {
      const param = statusFilter ? `?status=${statusFilter}&limit=1000` : '?limit=1000';
      return (await api.get(`/api/transfers${param}`, { signal })).data;
    },
  );
  const transfers = transfersQuery.data ?? [];
  const loading = transfersQuery.isLoading;

  const loadTransfers = useCallback(async () => {
    invalidateQueryCache('transfers');
  }, []);

  const executeAction = async () => {
    if (!confirmAction) return;
    setActionBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.post(`/api/transfers/${confirmAction.id}/${confirmAction.action}`);
      setSuccess(`Transfer #${res.data.id} status updated to '${res.data.status}'.`);
      setConfirmAction(null);
      loadTransfers();
    } catch (err) {
      setError(getErrorMessage(err));
      setConfirmAction(null);
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Transfer Management</h1>
          <p className="text-sm text-[#B4B4BE]">
            Human-in-the-loop approval, dispatch, and atomic inventory receipt workflow
          </p>
        </div>

        <select
          aria-label="Filter transfers by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
        >
          <option value="">All Statuses</option>
          <option value="proposed">Proposed</option>
          <option value="approved">Approved</option>
          <option value="in_transit">In Transit</option>
          <option value="completed">Completed</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {transfersQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(transfersQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {loading ? (
        <LoadingSpinner label="Loading transfers..." />
      ) : transfers.length === 0 ? (
        <EmptyState
          title="No transfers found"
          description="Create transfer proposals from the Smart Redistribution Engine."
        />
      ) : (
        <TransfersTable transfers={transfers} canApprove={canApprove} onActionRequest={setConfirmAction} />
      )}

      <ConfirmDialog
        open={!!confirmAction}
        title="Confirm Transfer Action"
        message={confirmAction?.label || ''}
        danger={confirmAction?.action === 'reject'}
        busy={actionBusy}
        onConfirm={executeAction}
        onCancel={() => setConfirmAction(null)}
      />
    </div>
  );
};
