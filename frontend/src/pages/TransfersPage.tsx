import React, { useCallback, useState } from 'react';
import { Check, PackageCheck, Send, XCircle } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { useAuth } from '../contexts/AuthContext';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
  riskVariant,
} from '../components/UI';

interface Transfer {
  id: number;
  source_facility_name: string;
  destination_facility_name: string;
  medicine_name: string;
  batch_number: string;
  quantity: number;
  transportation_time_days: number;
  status: string;
  created_at: string;
}

export const TransfersPage: React.FC = () => {
  const { user } = useAuth();
  const [statusFilter, setStatusFilter] = useState('');
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState<{
    id: number;
    action: 'approve' | 'reject' | 'dispatch' | 'receive';
    label: string;
  } | null>(null);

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
          <h1 className="text-2xl font-bold text-slate-900">Transfer Management</h1>
          <p className="text-sm text-slate-600">
            Human-in-the-loop approval, dispatch, and atomic inventory receipt workflow
          </p>
        </div>

        <select
          aria-label="Filter transfers by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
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
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
                <tr>
                  <th scope="col" className="py-3 px-4">ID</th>
                  <th scope="col" className="py-3 px-4">Medicine &amp; Batch</th>
                  <th scope="col" className="py-3 px-4">Route</th>
                  <th scope="col" className="py-3 px-4">Quantity</th>
                  <th scope="col" className="py-3 px-4">Transit</th>
                  <th scope="col" className="py-3 px-4">Status</th>
                  <th scope="col" className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {transfers.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4 font-mono text-xs">#{t.id}</td>
                    <td className="py-3 px-4">
                      <p className="font-semibold text-slate-900">{t.medicine_name}</p>
                      <p className="text-xs text-slate-600">Batch: {t.batch_number}</p>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <p className="text-slate-700">From: {t.source_facility_name}</p>
                      <p className="text-brand-800 font-medium">To: {t.destination_facility_name}</p>
                    </td>
                    <td className="py-3 px-4 font-semibold">{t.quantity}</td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      {t.transportation_time_days}d
                    </td>
                    <td className="py-3 px-4">
                      <Badge variant={riskVariant(t.status)}>{t.status}</Badge>
                    </td>
                    <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                      {t.status === 'proposed' && canApprove && (
                        <>
                          <Button
                            size="sm"
                            onClick={() =>
                              setConfirmAction({
                                id: t.id,
                                action: 'approve',
                                label: `Approve transfer #${t.id} (${t.quantity} units)?`,
                              })
                            }
                          >
                            <Check className="w-3.5 h-3.5" />
                            Approve
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() =>
                              setConfirmAction({
                                id: t.id,
                                action: 'reject',
                                label: `Reject transfer #${t.id}?`,
                              })
                            }
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            Reject
                          </Button>
                        </>
                      )}
                      {t.status === 'approved' && (
                        <Button
                          size="sm"
                          onClick={() =>
                            setConfirmAction({
                              id: t.id,
                              action: 'dispatch',
                              label: `Dispatch transfer #${t.id} and deduct source stock?`,
                            })
                          }
                        >
                          <Send className="w-3.5 h-3.5" />
                          Dispatch
                        </Button>
                      )}
                      {t.status === 'in_transit' && (
                        <Button
                          size="sm"
                          onClick={() =>
                            setConfirmAction({
                              id: t.id,
                              action: 'receive',
                              label: `Confirm receipt of transfer #${t.id} at destination?`,
                            })
                          }
                        >
                          <PackageCheck className="w-3.5 h-3.5" />
                          Confirm Receipt
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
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
