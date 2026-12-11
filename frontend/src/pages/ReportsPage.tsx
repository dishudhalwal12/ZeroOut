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
import {
  CHART_ACCENT_LAVENDER,
  CHART_FALLBACK_COLOR,
  CHART_GRID_STROKE,
  CHART_LAVENDER,
  CHART_TICK_FILL,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
  CHART_TOOLTIP_STYLE,
  EXPIRY_COLORS,
  RISK_COLORS,
} from '../constants/charts';
interface ReportSummary {
  risk_counts: Record<string, number>;
  expiry_counts: Record<string, number>;
  expiry_units: Record<string, number>;
  transfers_completed: number;
  transfers_pending: number;
  procurement_recommendations_count: number;
  estimated_total_procurement_cost: number;
}

/** Executive reports: summary, accessible charts, CSV export. */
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
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Analytics &amp; Reports</h1>
          <p className="text-sm text-[#B4B4BE]">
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
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">
                Stockout Risk Breakdown
              </h2>
              <AccessibleChart
                label={'Stockout risk breakdown by level'}
                heightClass="h-64"
                summary={riskChart.map((r) => ({ label: r.name, value: r.count }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={riskChart}>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke={CHART_GRID_STROKE} />
                    <XAxis dataKey="name" tick={{ fontSize: 12, fill: CHART_TICK_FILL }} />
                    <YAxis tick={{ fontSize: 12, fill: CHART_TICK_FILL }} />
                    <Tooltip contentStyle={CHART_TOOLTIP_STYLE} itemStyle={CHART_TOOLTIP_ITEM_STYLE} labelStyle={CHART_TOOLTIP_LABEL_STYLE} />
                    <Bar dataKey="count" fill={CHART_LAVENDER} radius={[6, 6, 0, 0]}>
                      {riskChart.map((entry) => (
                        <Cell key={entry.name} fill={RISK_COLORS[entry.name] || CHART_FALLBACK_COLOR} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>

            <Card className="p-5">
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">
                Inventory Units by Expiry Category
              </h2>
              <AccessibleChart
                label={'Inventory units by expiry category'}
                heightClass="h-64"
                summary={expiryChart.map((e) => ({ label: e.name, value: e.units }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={expiryChart}>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke={CHART_GRID_STROKE} />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: CHART_TICK_FILL }} />
                    <YAxis tick={{ fontSize: 12, fill: CHART_TICK_FILL }} />
                    <Tooltip contentStyle={CHART_TOOLTIP_STYLE} itemStyle={CHART_TOOLTIP_ITEM_STYLE} labelStyle={CHART_TOOLTIP_LABEL_STYLE} />
                    <Bar dataKey="units" fill={CHART_ACCENT_LAVENDER} radius={[6, 6, 0, 0]}>
                      {expiryChart.map((entry) => (
                        <Cell key={entry.name} fill={EXPIRY_COLORS[entry.name] || CHART_FALLBACK_COLOR} />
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
