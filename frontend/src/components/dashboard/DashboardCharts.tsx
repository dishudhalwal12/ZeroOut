import React from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AccessibleChart, Card } from '../UI';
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
} from '../../constants/charts';

const TREND_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** Crisp axis dates ("Nov 16") parsed without timezone day-shifts. */
function formatTrendDate(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (match) return `${TREND_MONTHS[Number(match[2]) - 1]} ${Number(match[3])}`;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : `${TREND_MONTHS[parsed.getMonth()]} ${parsed.getDate()}`;
}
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
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">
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
                    <Tooltip contentStyle={CHART_TOOLTIP_STYLE} itemStyle={CHART_TOOLTIP_ITEM_STYLE} labelStyle={CHART_TOOLTIP_LABEL_STYLE} />
                  </PieChart>
                </ResponsiveContainer>
                <div aria-hidden="true" className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                  <span className="font-serif text-4xl tabular-nums text-[#F8F8FA] leading-none">{riskTotal}</span>
                  <span className="mt-1 text-[11px] font-medium uppercase tracking-wider text-[#B4B4BE]">Monitored</span>
                </div>
                </div>
              </AccessibleChart>
              <div className="mt-3 grid grid-cols-2 gap-1.5">
                {riskDist.map((r) => (
                  <div key={r.risk_level} className="flex items-center gap-2 rounded-full border border-white/10 bg-[#23232A] px-3 py-1.5 text-xs">
                    <span
                      className="w-2.5 h-2.5 rounded-full"
                      style={{ backgroundColor: RISK_COLORS[r.risk_level] || CHART_FALLBACK_COLOR }}
                    />
                    <span className="flex-1 text-[#B4B4BE] tabular-nums">
                      {r.risk_level}: <strong className="text-[#F8F8FA]">{r.count}</strong>
                    </span>
                    <span className="tabular-nums text-[#B4B4BE]">{riskTotal > 0 ? ((r.count / riskTotal) * 100).toFixed(1) : '0.0'}%</span>
                  </div>
                ))}
              </div>
            </Card>

            <Card className="p-5 lg:col-span-7">
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">
                Network Consumption Trend ({daysFilter} Days)
              </h2>
              <AccessibleChart
                label={`Network medicine consumption trend over the last ${daysFilter} days`}
                heightClass="h-64"
                summary={trends.map((t) => ({ label: t.date, value: t.quantity_consumed }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trends} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
                    <defs>
                      <linearGradient id="consumptionLavenderFade" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={CHART_LAVENDER} stopOpacity={0.45} />
                        <stop offset="100%" stopColor={CHART_LAVENDER} stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <XAxis dataKey="date" tick={{ fontSize: 11, fill: CHART_TICK_FILL }} minTickGap={24} tickFormatter={formatTrendDate} />
                    <YAxis width={44} tick={{ fontSize: 11, fill: CHART_TICK_FILL }} />
                    <Tooltip contentStyle={CHART_TOOLTIP_STYLE} itemStyle={CHART_TOOLTIP_ITEM_STYLE} labelStyle={CHART_TOOLTIP_LABEL_STYLE} />
                    <Area type="monotone" dataKey="quantity_consumed" stroke={CHART_LAVENDER} strokeWidth={2.5} fill="url(#consumptionLavenderFade)" dot={false} activeDot={{ r: 4, fill: CHART_LAVENDER, stroke: '#0B0B0D', strokeWidth: 2 }} name="Daily Units" />
                  </AreaChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>    </>
  );
};

/** Expiry-bucket bar chart. */
export const ExpiryChart: React.FC<{ expiryChartData: ExpiryChartPoint[] }> = ({ expiryChartData }) => (
            <Card className="p-5 lg:col-span-6">
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">
                Batch Expiry Monitoring
              </h2>
              <AccessibleChart
                label={'Batch expiry monitoring by category'}
                heightClass="h-64"
                summary={expiryChartData.map((e) => ({ label: e.name, value: e.value }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={expiryChartData} layout="vertical" margin={{ top: 5, right: 40, bottom: 5, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={CHART_GRID_STROKE} />
                    <XAxis type="number" tick={{ fontSize: 11, fill: CHART_TICK_FILL }} />
                    <YAxis dataKey="name" type="category" width={152} tick={{ fontSize: 12, fill: '#C9C9D2' }} />
                    <Tooltip contentStyle={CHART_TOOLTIP_STYLE} itemStyle={CHART_TOOLTIP_ITEM_STYLE} labelStyle={CHART_TOOLTIP_LABEL_STYLE} />
                    <Bar dataKey="value" fill={CHART_ACCENT_LAVENDER} radius={[0, 6, 6, 0]} name="Batches" barSize={22} background={{ fill: '#242429' }}>
                      {expiryChartData.map((entry) => (
                        <Cell key={entry.name} fill={EXPIRY_COLORS[entry.name] || CHART_FALLBACK_COLOR} />
                      ))}
                      <LabelList dataKey="value" position="right" fill="#B4B4BE" fontSize={11} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>
);

/** Facility stock comparison bar chart. */
export const FacilityComparisonChart: React.FC<{ facComp: FacilityComparisonPoint[] }> = ({ facComp }) => (
            <Card className="p-5 lg:col-span-7">
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">
                Facility-Wise Inventory Comparison (Units)
              </h2>
              <AccessibleChart
                label={'Facility-wise inventory comparison in units'}
                heightClass="h-72"
                summary={facComp.map((f) => ({ label: f.facility_code, value: f.total_units }))}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={facComp} layout="vertical" barCategoryGap="28%" margin={{ top: 5, right: 44, bottom: 5, left: 0 }}>
                    <CartesianGrid horizontal={false} strokeDasharray="3 3" stroke={CHART_GRID_STROKE} />
                    <XAxis type="number" tick={{ fontSize: 11, fill: CHART_TICK_FILL }} />
                    <YAxis dataKey="facility_code" type="category" width={52} interval={0} tick={{ fontSize: 11, fill: '#C9C9D2' }} />
                    <Tooltip contentStyle={CHART_TOOLTIP_STYLE} itemStyle={CHART_TOOLTIP_ITEM_STYLE} labelStyle={CHART_TOOLTIP_LABEL_STYLE} />
                    <Bar dataKey="total_units" fill={CHART_LAVENDER} radius={[0, 4, 4, 0]} name="Total Units" maxBarSize={44} barSize={12} background={{ fill: '#242429' }}>
                      <LabelList dataKey="total_units" position="right" fill="#B4B4BE" fontSize={11} formatter={(value: number | string) => Number(value).toLocaleString()} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </AccessibleChart>
            </Card>
);
