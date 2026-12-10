import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowLeftRight,
  Boxes,
  Building2,
  CalendarClock,
  Pill,
  RefreshCw,
  ShieldCheck,
  ShoppingCart,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, getErrorMessage } from '../services/api';
import { useQueryResource } from '../hooks/useQueryResource';
import {
  AccessibleChart,
  Badge,
  Button,
  Card,
  ErrorBanner,
  LoadingSpinner,
  StatCard,
  riskVariant,
} from '../components/UI';

interface DashboardSummary {
  total_facilities: number;
  total_medicines: number;
  total_inventory_units: number;
  critical_stockout_risks: number;
  approaching_expiry_batches: number;
  facilities_with_surplus: number;
  pending_redistribution_proposals: number;
  pending_procurement_recommendations: number;
  estimated_shortages_preventable: number;
  expiry_breakdown: Record<string, number>;
  predictions_warmup_status?: string;
}

interface RecentAlert {
  id: number;
  severity: string;
  title: string;
  message: string;
  is_resolved: boolean;
}

interface RecentAuditLog {
  id: number;
  action: string;
  entity_type: string;
  description: string;
  timestamp: string;
}

const RISK_COLORS: Record<string, string> = {
  Critical: '#dc2626',
  High: '#0f766e',
  Medium: '#b45309',
  Low: '#18181b',
};

const EXPIRY_COLORS: Record<string, string> = {
  Expired: '#dc2626',
  Critical: '#b45309',
  'Approaching Expiry': '#0f766e',
  Safe: '#18181b',
};

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const [selectedFacility, setSelectedFacility] = useState<string>('');
  const [daysFilter, setDaysFilter] = useState<number>(30);
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);

  const dashboardQuery = useQueryResource(
    ['dashboard', selectedFacility, daysFilter],
    async (signal) => {
      const facParam = selectedFacility ? `?facility_id=${selectedFacility}` : '';
      const trendParam = selectedFacility
        ? `?days=${daysFilter}&facility_id=${selectedFacility}`
        : `?days=${daysFilter}`;

      const [sumRes, riskRes, trendRes, compRes, actRes, facRes] = await Promise.all([
        api.get(`/api/dashboard/summary${facParam}`, { signal }),
        api.get(`/api/dashboard/risk-distribution${facParam}`, { signal }),
        api.get(`/api/dashboard/consumption-trends${trendParam}`, { signal }),
        api.get('/api/dashboard/facility-comparison', { signal }),
        api.get('/api/dashboard/activity', { signal }),
        api.get('/api/facilities', { signal }),
      ]);
      return {
        summary: sumRes.data as DashboardSummary,
        riskDist: riskRes.data as { risk_level: string; count: number }[],
        trends: trendRes.data as { date: string; quantity_consumed: number }[],
        facComp: compRes.data as { facility_code: string; total_units: number }[],
        activity: actRes.data as { recent_alerts: RecentAlert[]; recent_audit_logs: RecentAuditLog[] },
        facilities: facRes.data as { id: number; facility_name: string }[],
      };
    },
  );

  const summary = dashboardQuery.data?.summary ?? null;
  const riskDist = dashboardQuery.data?.riskDist ?? [];
  const trends = dashboardQuery.data?.trends ?? [];
  const facComp = dashboardQuery.data?.facComp ?? [];
  const activity = dashboardQuery.data?.activity ?? { recent_alerts: [], recent_audit_logs: [] };
  const facilities = dashboardQuery.data?.facilities ?? [];
  const loading = dashboardQuery.isLoading;

  const loadData = () => {
    setError(null);
    setQueryErrorDismissed(false);
    void dashboardQuery.invalidate();
  };

  if (loading && !summary) return <LoadingSpinner label="Loading Central Command Dashboard..." />;

  const expiryChartData = summary
    ? Object.entries(summary.expiry_breakdown).map(([name, value]) => ({ name, value }))
    : [];

  const riskTotal = riskDist.reduce((sum, r) => sum + r.count, 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Central Command Dashboard</h1>
          <p className="text-sm text-slate-600">
            Network-wide predictive stockout, expiry, and redistribution intelligence
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 rounded-2xl border border-slate-200/90 bg-white/75 p-2 shadow-sm backdrop-blur-md">
          <select
            aria-label="Filter by facility"
            value={selectedFacility}
            onChange={(e) => setSelectedFacility(e.target.value)}
            className="px-3 py-2 text-sm bg-white border border-slate-500 rounded-xl focus:ring-2 focus:ring-brand-700 outline-none"
          >
            <option value="">All Network Facilities</option>
            {facilities.map((f) => (
              <option key={f.id} value={f.id}>
                {f.facility_name}
              </option>
            ))}
          </select>

          <select
            aria-label="Consumption trend window"
            value={daysFilter}
            onChange={(e) => setDaysFilter(Number(e.target.value))}
            className="px-3 py-2 text-sm bg-white border border-slate-500 rounded-xl focus:ring-2 focus:ring-brand-700 outline-none"
          >
            <option value={14}>Last 14 Days</option>
            <option value={30}>Last 30 Days</option>
            <option value={90}>Last 90 Days</option>
          </select>

          <Button variant="outline" size="md" onClick={loadData}>
            <RefreshCw className="w-4 h-4" />
            Refresh
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {dashboardQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner
          message={getErrorMessage(dashboardQuery.error)}
          onDismiss={() => setQueryErrorDismissed(true)}
        />
      )}

      {summary?.predictions_warmup_status === 'running' && (
        <Card className="p-3.5 bg-accent-50 border-accent-200 text-accent-900 text-xs flex items-center justify-between">
          <span>
            Initial ML demand forecasting is warming up in the background. Click Refresh in a few seconds for complete risk counts.
          </span>
          <Button size="sm" variant="outline" onClick={loadData}>
            Refresh Now
          </Button>
        </Card>
      )}

      {summary && (
        <>
          {/* Network Pulse + KPI Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="relative overflow-hidden rounded-2xl border border-brand-900 bg-brand-900 p-5 text-white shadow-[0_1px_2px_rgba(9,9,11,0.2),0_16px_32px_-16px_rgba(9,9,11,0.35)] lg:col-span-5">
              <div aria-hidden="true" className="pointer-events-none absolute -right-10 -top-10 h-36 w-36 rounded-full bg-white/5" />
              <div className="relative flex items-start justify-between gap-3">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-300">Critical / High Risk</p>
                  <p className="mt-2 text-4xl font-bold tracking-tight tabular-nums text-white">{summary.critical_stockout_risks}</p>
                  <p className="mt-1 text-xs text-slate-300">Facility-medicine pairs at risk</p>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/10 p-2.5 text-white">
                  <AlertTriangle className="h-5 w-5" />
                </div>
              </div>
              <p className="relative mt-5 text-xs font-semibold uppercase tracking-[0.08em] text-slate-300">
                Recommended Intelligence Workflows:
              </p>
              <div className="relative mt-2.5 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => navigate('/predictions')}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3 py-1.5 text-xs font-semibold text-brand-900 shadow-sm transition-colors hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
                >
                  <Activity className="w-3.5 h-3.5" />
                  Run Stockout Predictions
                </button>
                <button
                  type="button"
                  onClick={() => navigate('/redistribution')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-medium text-white backdrop-blur-sm transition-colors hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
                >
                  <ArrowLeftRight className="w-3.5 h-3.5" />
                  Optimize Redistribution
                </button>
                <button
                  type="button"
                  onClick={() => navigate('/procurement')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-medium text-white backdrop-blur-sm transition-colors hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
                >
                  <ShoppingCart className="w-3.5 h-3.5" />
                  Procurement Plan ({summary.pending_procurement_recommendations})
                </button>
                <button
                  type="button"
                  onClick={() => navigate('/simulation')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-medium text-white backdrop-blur-sm transition-colors hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
                >
                  <Boxes className="w-3.5 h-3.5" />
                  What-If Simulator
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:col-span-7">
              <StatCard
                title="Connected Facilities"
                value={summary.total_facilities}
                subtitle={`${summary.facilities_with_surplus} with surplus stock`}
                icon={<Building2 className="w-5 h-5" />}
                accent="navy"
              />
              <StatCard
                title="Monitored Medicines"
                value={summary.total_medicines}
                subtitle={`${summary.total_inventory_units.toLocaleString()} total units`}
                icon={<Pill className="w-5 h-5" />}
                accent="navy"
              />
              <StatCard
                title="Expiry Watchlist"
                value={summary.approaching_expiry_batches}
                subtitle="Expired or expiring <=45d"
                icon={<CalendarClock className="w-5 h-5" />}
                accent="amber"
              />
              <StatCard
                title="Shortages Preventable"
                value={summary.estimated_shortages_preventable}
                subtitle={`${summary.pending_redistribution_proposals} redistributions | ${summary.pending_procurement_recommendations} POs`}
                icon={<ShieldCheck className="w-5 h-5" />}
                accent="green"
              />
            </div>
          </div>

          {/* Risk Distribution & Consumption Trend */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="p-5 lg:col-span-5">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Stockout Risk Distribution
              </h2>
              <AccessibleChart
                label={'Stockout risk distribution by risk level'}
                heightClass="h-64"
                summary={riskDist.map((r) => ({ label: r.risk_level, value: r.count }))}
              >
                <div className="relative h-full w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={riskDist}
                      dataKey="count"
                      nameKey="risk_level"
                      cx="50%"
                      cy="50%"
                      innerRadius="68%"
                      outerRadius="86%"
                      paddingAngle={3}
                      cornerRadius={4}
                      startAngle={90}
                      endAngle={-270}
                    >
                      {riskDist.map((entry) => (
                        <Cell
                          key={entry.risk_level}
                          fill={RISK_COLORS[entry.risk_level] || '#64748b'}
                        />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                  </PieChart>
                </ResponsiveContainer>
                <div aria-hidden="true" className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                  <span className="text-3xl font-bold tabular-nums text-slate-900 leading-none">{riskTotal}</span>
                  <span className="mt-1 text-[11px] font-medium uppercase tracking-wider text-slate-600">Monitored</span>
                </div>
                </div>
              </AccessibleChart>
              <div className="mt-3 grid grid-cols-2 gap-1.5">
                {riskDist.map((r) => (
                  <div key={r.risk_level} className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50/80 px-3 py-1.5 text-xs">
                    <span
                      className="w-2.5 h-2.5 rounded-full"
                      style={{ backgroundColor: RISK_COLORS[r.risk_level] || '#64748b' }}
                    />
                    <span className="flex-1 text-slate-600 tabular-nums">
                      {r.risk_level}: <strong>{r.count}</strong>
                    </span>
                    <span className="tabular-nums text-slate-600">{riskTotal > 0 ? ((r.count / riskTotal) * 100).toFixed(1) : '0.0'}%</span>
                  </div>
                ))}
              </div>
            </Card>

            <Card className="p-5 lg:col-span-7">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Network Consumption Trend ({daysFilter} Days)
              </h2>
              <AccessibleChart
                label={`Network medicine consumption trend over the last ${daysFilter} days`}
                heightClass="h-64"
                summary={trends.map((t) => ({ label: t.date, value: t.quantity_consumed }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={trends} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={24} />
                    <YAxis width={44} tick={{ fontSize: 11 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="quantity_consumed" fill="#e4e4e7" barSize={10} radius={[3, 3, 0, 0]} name="Daily Units" />
                    <Line type="monotone" dataKey="quantity_consumed" stroke="#18181b" strokeWidth={2.25} dot={false} activeDot={{ r: 4, fill: '#0f766e', stroke: '#ffffff', strokeWidth: 2 }} name="Trend" />
                  </ComposedChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>
          </div>

          {/* Expiry Monitoring & Recent Alerts */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="p-5 lg:col-span-6">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Batch Expiry Monitoring
              </h2>
              <AccessibleChart
                label={'Batch expiry monitoring by category'}
                heightClass="h-64"
                summary={expiryChartData.map((e) => ({ label: e.name, value: e.value }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={expiryChartData} layout="vertical" margin={{ top: 5, right: 40, bottom: 5, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis dataKey="name" type="category" width={118} tick={{ fontSize: 12, fill: '#475569' }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="value" fill="#0f766e" radius={[0, 6, 6, 0]} name="Batches" barSize={22} background={{ fill: '#f4f4f5' }}>
                      {expiryChartData.map((entry) => (
                        <Cell key={entry.name} fill={EXPIRY_COLORS[entry.name] || '#18181b'} />
                      ))}
                      <LabelList dataKey="value" position="right" fill="#475569" fontSize={11} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>

            <Card className="p-5 lg:col-span-6">
              <div className="flex items-center justify-between mb-3">
                <h2 className="text-sm font-semibold text-slate-800">Recent Supply Alerts</h2>
                <Button size="sm" variant="outline" onClick={() => navigate('/alerts')}>
                  View All
                </Button>
              </div>
              <div className="space-y-2.5">
                {activity.recent_alerts.slice(0, 5).map((a) => (
                  <div
                    key={a.id}
                    className="p-3 rounded-xl border border-slate-200 bg-slate-50/70 flex items-start justify-between gap-3"
                  >
                    <div>
                      <p className="text-xs font-semibold text-slate-800">{a.title}</p>
                      <p className="text-xs text-slate-600 mt-0.5">{a.message}</p>
                    </div>
                    <Badge variant={riskVariant(a.severity)}>{a.severity}</Badge>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          {/* Facility Comparison & Recent Audit */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="p-5 lg:col-span-7">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Facility-Wise Inventory Comparison (Units)
              </h2>
              <AccessibleChart
                label={'Facility-wise inventory comparison in units'}
                heightClass="h-72"
                summary={facComp.map((f) => ({ label: f.facility_code, value: f.total_units }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={facComp} layout="vertical" barCategoryGap="28%" margin={{ top: 5, right: 44, bottom: 5, left: 0 }}>
                    <CartesianGrid horizontal={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis dataKey="facility_code" type="category" width={52} interval={0} tick={{ fontSize: 11 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="total_units" fill="#18181b" radius={[0, 4, 4, 0]} name="Total Units" maxBarSize={44} barSize={12} background={{ fill: '#f4f4f5' }}>
                      <LabelList dataKey="total_units" position="right" fill="#475569" fontSize={11} formatter={(value: number | string) => Number(value).toLocaleString()} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>

            <Card className="p-5 lg:col-span-5">
              <h2 className="text-sm font-semibold text-slate-800 mb-3">Recent Audit Activity</h2>
              <div className="space-y-2">
                {activity.recent_audit_logs.slice(0, 6).map((log) => (
                  <div
                    key={log.id}
                    className="py-2 border-b border-slate-100 last:border-0 flex items-start justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <span className="inline-block rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                        {log.action}
                      </span>
                      <p className="mt-1 truncate text-xs text-slate-600" title={log.description}>{log.description}</p>
                    </div>
                    <span className="text-[10px] text-slate-600 shrink-0">
                      {new Date(log.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
};
