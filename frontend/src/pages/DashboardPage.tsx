import React, { useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { useQueryResource } from '../hooks/useQueryResource';
import { Button, Card, ErrorBanner, LoadingSpinner } from '../components/UI';
import { NetworkPulseHero } from '../components/dashboard/NetworkPulseHero';
import {
  ExpiryChart,
  FacilityComparisonChart,
  RiskTrendCharts,
} from '../components/dashboard/DashboardCharts';
import { RecentAlertsCard, RecentAuditCard } from '../components/dashboard/ActivityFeeds';
import type {
  ConsumptionTrendPoint,
  DashboardSummary,
  FacilityComparisonPoint,
  RecentAlert,
  RecentAuditLog,
  RiskDistributionPoint,
} from '../components/dashboard/DashboardCharts';

/** Central command dashboard: network KPIs and risk overview. */
export const DashboardPage: React.FC = () => {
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
        riskDist: riskRes.data as RiskDistributionPoint[],
        trends: trendRes.data as ConsumptionTrendPoint[],
        facComp: compRes.data as FacilityComparisonPoint[],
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
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Central Command Dashboard</h1>
          <p className="text-sm text-[#B4B4BE]">
            Network-wide predictive stockout, expiry, and redistribution intelligence
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 rounded-2xl border border-white/10 bg-[#1B1B1F] p-2 shadow-sm backdrop-blur-md">
          <select
            aria-label="Filter by facility"
            value={selectedFacility}
            onChange={(e) => setSelectedFacility(e.target.value)}
            className="px-3 py-2 text-sm bg-[#1B1B1F] border border-[#8E8E9A] rounded-xl focus:ring-2 focus:ring-[#C7B8EA] outline-none"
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
            className="px-3 py-2 text-sm bg-[#1B1B1F] border border-[#8E8E9A] rounded-xl focus:ring-2 focus:ring-[#C7B8EA] outline-none"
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
        <Card className="p-3.5 bg-[#22301A] border-[#4A5A38] text-[#C8E2B1] text-xs flex items-center justify-between">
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
          <NetworkPulseHero summary={summary} />

          {/* Risk Distribution & Consumption Trend */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <RiskTrendCharts riskDist={riskDist} trends={trends} daysFilter={daysFilter} />
          </div>

          {/* Expiry Monitoring & Recent Alerts */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <ExpiryChart expiryChartData={expiryChartData} />
            <RecentAlertsCard alerts={activity.recent_alerts} />
          </div>

          {/* Facility Comparison & Recent Audit */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <FacilityComparisonChart facComp={facComp} />
            <RecentAuditCard auditLogs={activity.recent_audit_logs} />
          </div>
        </>
      )}
    </div>
  );
};
