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
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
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
          {/* KPI Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-4">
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
              title="Critical / High Risk"
              value={summary.critical_stockout_risks}
              subtitle="Facility-medicine pairs at risk"
              icon={<AlertTriangle className="w-5 h-5" />}
              accent="red"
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

          {/* Quick Actions Bar */}
          <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm font-medium text-brand-900">
              Recommended Intelligence Workflows:
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => navigate('/predictions')}>
                <Activity className="w-3.5 h-3.5" />
                Run Stockout Predictions
              </Button>
              <Button size="sm" onClick={() => navigate('/redistribution')}>
                <ArrowLeftRight className="w-3.5 h-3.5" />
                Optimize Redistribution
              </Button>
              <Button size="sm" variant="outline" onClick={() => navigate('/procurement')}>
                <ShoppingCart className="w-3.5 h-3.5" />
                Procurement Plan ({summary.pending_procurement_recommendations})
              </Button>
              <Button size="sm" variant="outline" onClick={() => navigate('/simulation')}>
                <Boxes className="w-3.5 h-3.5" />
                What-If Simulator
              </Button>
            </div>
          </Card>

          {/* Charts Row 1 */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="p-5 lg:col-span-8">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Network Consumption Trend ({daysFilter} Days)
              </h2>
              <AccessibleChart
                label={`Network medicine consumption trend over the last ${daysFilter} days`}
                heightClass="h-64"
                summary={trends.map((t) => ({ label: t.date, value: t.quantity_consumed }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trends}>
                    <defs>
                      <linearGradient id="consumptionFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#18181b" stopOpacity={0.14} />
                        <stop offset="100%" stopColor="#18181b" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={24} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Area
                      type="monotone"
                      dataKey="quantity_consumed"
                      stroke="#18181b"
                      fill="url(#consumptionFill)"
                      name="Units Consumed"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>

            <Card className="p-5 lg:col-span-4">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Stockout Risk Distribution
              </h2>
              <AccessibleChart
                label={'Stockout risk distribution by risk level'}
                heightClass="h-64"
                summary={riskDist.map((r) => ({ label: r.risk_level, value: r.count }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={riskDist}
                      dataKey="count"
                      nameKey="risk_level"
                      cx="50%"
                      cy="50%"
                      innerRadius={48}
                      outerRadius={80}
                      paddingAngle={3}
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
              </AccessibleChart>
              <div className="flex flex-wrap justify-center gap-3 mt-2">
                {riskDist.map((r) => (
                  <div key={r.risk_level} className="flex items-center gap-1.5 text-xs">
                    <span
                      className="w-2.5 h-2.5 rounded-full"
                      style={{ backgroundColor: RISK_COLORS[r.risk_level] || '#64748b' }}
                    />
                    <span className="text-slate-600 tabular-nums">
                      {r.risk_level}: <strong>{r.count}</strong>
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          {/* Charts Row 2 */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="p-5 lg:col-span-7">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Facility-Wise Inventory Comparison (Units)
              </h2>
              <AccessibleChart
                label={'Facility-wise inventory comparison in units'}
                heightClass="h-64"
                summary={facComp.map((f) => ({ label: f.facility_code, value: f.total_units }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={facComp}>
                    <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis dataKey="facility_code" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="total_units" fill="#18181b" radius={[6, 6, 0, 0]} name="Total Units" />
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>

            <Card className="p-5 lg:col-span-5">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">
                Batch Expiry Monitoring
              </h2>
              <AccessibleChart
                label={'Batch expiry monitoring by category'}
                heightClass="h-64"
                summary={expiryChartData.map((e) => ({ label: e.name, value: e.value }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={expiryChartData} layout="vertical">
                    <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis dataKey="name" type="category" width={110} tick={{ fontSize: 11 }} />
                    <Tooltip contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }} />
                    <Bar dataKey="value" fill="#0f766e" radius={[0, 6, 6, 0]} name="Batches" />
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>
          </div>

          {/* Recent Alerts & Activity */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="p-5">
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

            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-800 mb-3">Recent Audit Activity</h2>
              <div className="space-y-2">
                {activity.recent_audit_logs.slice(0, 6).map((log) => (
                  <div
                    key={log.id}
                    className="py-2 border-b border-slate-100 last:border-0 flex items-start justify-between gap-2"
                  >
                    <div>
                      <span className="text-[11px] font-mono font-semibold text-brand-700">
                        {log.action}
                      </span>
                      <p className="text-xs text-slate-600">{log.description}</p>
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
