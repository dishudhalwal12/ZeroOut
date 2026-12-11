import React, { useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { Badge, Button, Card, ErrorBanner, LoadingSpinner, SuccessBanner, riskVariant } from '../components/UI';

interface AlertItem {
  id: number;
  severity: string;
  title: string;
  message: string;
  is_resolved: boolean;
}

interface AuditLogItem {
  id: number;
  action: string;
  entity_type: string;
  description: string;
  timestamp: string;
}

interface AlertsData {
  alerts: AlertItem[];
  logs: AuditLogItem[];
}

/** Unresolved stockout alerts with resolve actions. */
export const AlertsPage: React.FC = () => {
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);

  const alertsQuery = useQueryResource<AlertsData>(
    ['alerts-and-audit'],
    async (signal) => {
      const [aRes, lRes] = await Promise.all([
        api.get('/api/alerts', { signal }),
        api.get('/api/audit-logs', { signal }),
      ]);
      return { alerts: aRes.data, logs: lRes.data };
    },
  );
  const alerts = alertsQuery.data?.alerts ?? [];
  const logs = alertsQuery.data?.logs ?? [];
  const loading = alertsQuery.isLoading;

  const handleResolve = async (id: number) => {
    try {
      await api.post(`/api/alerts/${id}/resolve`);
      setSuccess(`Alert #${id} marked as resolved.`);
      invalidateQueryCache('alerts-and-audit');
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  if (loading) return <LoadingSpinner label="Loading alerts & audit logs..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Alerts &amp; Audit Trail</h1>
        <p className="text-sm text-[#B4B4BE]">
          Real-time stockout warnings and immutable system audit log
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}
      {alertsQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(alertsQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-[#F8F8FA] mb-3">Active &amp; Recent Alerts</h2>
        <div className="divide-y divide-white/10">
          {alerts.map((a) => (
            <div
              key={a.id}
              className="flex flex-col justify-between gap-3 py-4 first:pt-1 last:pb-1 sm:flex-row sm:items-center"
            >
              <div>
                <div className="flex items-center gap-2">
                  <Badge variant={riskVariant(a.severity)}>{a.severity}</Badge>
                  <span className="font-semibold text-sm text-[#F8F8FA]">{a.title}</span>
                </div>
                <p className="text-xs text-[#B4B4BE] mt-1">{a.message}</p>
              </div>
              {!a.is_resolved ? (
                <Button
                  size="sm"
                  variant="outline"
                  className="shrink-0"
                  aria-label={`Resolve alert: ${a.title}`}
                  onClick={() => handleResolve(a.id)}
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Resolve
                </Button>
              ) : (
                <Badge variant="low">Resolved</Badge>
              )}
            </div>
          ))}
        </div>
      </Card>

      <Card className="overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/10 bg-[#23232A]">
          <h2 className="text-sm font-semibold text-[#F8F8FA]">System Audit Logs</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
              <caption className="sr-only">System audit logs</caption>
            <thead className="bg-[#23232A] border-b border-white/10 text-xs font-semibold text-[#B4B4BE] uppercase">
              <tr>
                <th scope="col" className="py-2.5 px-4">Timestamp</th>
                <th scope="col" className="py-2.5 px-4">Action</th>
                <th scope="col" className="py-2.5 px-4">Entity</th>
                <th scope="col" className="py-2.5 px-4">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10 text-xs">
              {logs.map((l) => (
                <tr key={l.id}>
                  <td className="py-2.5 px-4 text-[#B4B4BE] whitespace-nowrap">
                    {new Date(l.timestamp).toLocaleString()}
                  </td>
                  <td className="py-2.5 px-4 font-mono font-semibold text-[#C7B8EA]">{l.action}</td>
                  <td className="py-2.5 px-4 text-[#B4B4BE]">{l.entity_type}</td>
                  <td className="py-2.5 px-4 text-[#E4E4EA]">{l.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
};
