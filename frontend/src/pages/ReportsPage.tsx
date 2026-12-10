import React, { useState } from 'react';
import { CheckCircle2, ClipboardList, Clock, Download, IndianRupee } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, getErrorMessage } from '../services/api';
import { useQueryResource } from '../hooks/useQueryResource';
import { AccessibleChart, Button, Card, ErrorBanner, LoadingSpinner, StatCard } from '../components/UI';

const RISK_CHART_COLORS: Record<string, string> = {
  Critical: '#dc2626',
  High: '#0f766e',
  Medium: '#b45309',
  Low: '#18181b',
};

const EXPIRY_CHART_COLORS: Record<string, string> = {
  Expired: '#dc2626',
  Critical: '#b45309',
  'Approaching Expiry': '#0f766e',
  Safe: '#18181b',
};

interface ReportSummary {
  risk_counts: Record<string, number>;
  expiry_counts: Record<string, number>;
  expiry_units: Record<string, number>;
  transfers_completed: number;
  transfers_pending: number;
  procurement_recommendations_count: number;
  estimated_total_procurement_cost: number;
}

export const ReportsPage: React.FC = () => {
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);

  const summaryQuery = useQueryResource<ReportSummary>(
    ['reports-summary'],
    async (signal) => (await api.get('/api/reports/summary', { signal })).data,
  );
  const summary = summaryQuery.data ?? null;
  const loading = summaryQuery.isLoading;

  const handleDownloadCsv = async () => {
    try {
      const res = await api.get('/api/reports/export', { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', 'zeroout_intelligence_report.csv');
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  if (loading && !summary) return <LoadingSpinner label="Generating network analytics..." />;

  const riskChart = summary
    ? Object.entries(summary.risk_counts).map(([name, count]) => ({ name, count }))
    : [];
  const expiryChart = summary
    ? Object.entries(summary.expiry_units).map(([name, units]) => ({ name, units }))
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Analytics &amp; Reports</h1>
          <p className="text-sm text-slate-600">
            Executive supply-chain impact metrics, expiry wastage exposure, and CSV intelligence export
          </p>
        </div>
        <Button onClick={handleDownloadCsv} aria-label="Export predictions CSV report">
          <Download className="w-4 h-4" />
          Export Predictions CSV
        </Button>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {summaryQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner
          message={getErrorMessage(summaryQuery.error)}
          onDismiss={() => setQueryErrorDismissed(true)}
        />
      )}

      {summary && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              title="Transfers Completed"
              value={summary.transfers_completed}
              icon={<CheckCircle2 className="w-5 h-5" />}
              accent="green"
            />
            <StatCard
              title="Pending Transfers"
              value={summary.transfers_pending}
              icon={<Clock className="w-5 h-5" />}
              accent="amber"
            />
            <StatCard
              title="Procurement Recs"
              value={summary.procurement_recommendations_count}
              icon={<ClipboardList className="w-5 h-5" />}
              accent="navy"
            />
            <StatCard
              title="Est. Procurement Budget"
              value={`₹${summary.estimated_total_procurement_cost.toLocaleString()}`}
              icon={<IndianRupee className="w-5 h-5" />}
              accent="navy"
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Stockout Risk Breakdown
              </h2>
              <AccessibleChart
                label={'Stockout risk breakdown by level'}
                heightClass="h-64"
                summary={riskChart.map((r) => ({ label: r.name, value: r.count }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={riskChart}>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="count" fill="#18181b" radius={[6, 6, 0, 0]}>
                      {riskChart.map((entry) => (
                        <Cell key={entry.name} fill={RISK_CHART_COLORS[entry.name] || '#18181b'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>

            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Inventory Units by Expiry Category
              </h2>
              <AccessibleChart
                label={'Inventory units by expiry category'}
                heightClass="h-64"
                summary={expiryChart.map((e) => ({ label: e.name, value: e.units }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={expiryChart}>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 12 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="units" fill="#0f766e" radius={[6, 6, 0, 0]}>
                      {expiryChart.map((entry) => (
                        <Cell key={entry.name} fill={EXPIRY_CHART_COLORS[entry.name] || '#18181b'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>
          </div>
        </>
      )}
    </div>
  );
};
