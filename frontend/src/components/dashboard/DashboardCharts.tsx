import React from 'react';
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
import { AccessibleChart, Card } from '../UI';
import { CHART_ACCENT_TEAL, CHART_FALLBACK_COLOR, EXPIRY_COLORS, RISK_COLORS } from '../../constants/charts';
export interface DashboardSummary {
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

export interface RecentAlert {
  id: number;
  severity: string;
  title: string;
  message: string;
  is_resolved: boolean;
}

export interface RecentAuditLog {
  id: number;
  action: string;
  entity_type: string;
  description: string;
  timestamp: string;
}

export interface RiskDistributionPoint {
  risk_level: string;
  count: number;
}

export interface ConsumptionTrendPoint {
  date: string;
  quantity_consumed: number;
}

export interface FacilityComparisonPoint {
  facility_code: string;
  total_units: number;
}

export interface ExpiryChartPoint {
  name: string;
  value: number;
}


/** Risk-distribution donut/pie plus 30-day consumption trend. */
export const RiskTrendCharts: React.FC<{
  riskDist: RiskDistributionPoint[];
  trends: ConsumptionTrendPoint[];
  daysFilter: number;
}> = ({ riskDist, trends, daysFilter }) => {
  const riskTotal = riskDist.reduce((sum, r) => sum + r.count, 0);
  return (
    <>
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
                          fill={RISK_COLORS[entry.risk_level] || CHART_FALLBACK_COLOR}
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
                      style={{ backgroundColor: RISK_COLORS[r.risk_level] || CHART_FALLBACK_COLOR }}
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
                    <Line type="monotone" dataKey="quantity_consumed" stroke="#18181b" strokeWidth={2.25} dot={false} activeDot={{ r: 4, fill: CHART_ACCENT_TEAL, stroke: '#ffffff', strokeWidth: 2 }} name="Trend" />
                  </ComposedChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>    </>
  );
};

/** Expiry-bucket bar chart. */
export const ExpiryChart: React.FC<{ expiryChartData: ExpiryChartPoint[] }> = ({ expiryChartData }) => (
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
                    <Bar dataKey="value" fill={CHART_ACCENT_TEAL} radius={[0, 6, 6, 0]} name="Batches" barSize={22} background={{ fill: '#f4f4f5' }}>
                      {expiryChartData.map((entry) => (
                        <Cell key={entry.name} fill={EXPIRY_COLORS[entry.name] || '#18181b'} />
                      ))}
                      <LabelList dataKey="value" position="right" fill="#475569" fontSize={11} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>
);

/** Facility stock comparison bar chart. */
export const FacilityComparisonChart: React.FC<{ facComp: FacilityComparisonPoint[] }> = ({ facComp }) => (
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
);
