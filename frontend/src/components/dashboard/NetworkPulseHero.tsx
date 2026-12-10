import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowLeftRight,
  Boxes,
  Building2,
  CalendarClock,
  Pill,
  ShieldCheck,
  ShoppingCart,
} from 'lucide-react';
import { StatCard } from '../UI';
import type { DashboardSummary } from './DashboardCharts';

/** Dashboard hero strip surfacing headline network KPIs. */
export const NetworkPulseHero: React.FC<{ summary: DashboardSummary }> = ({ summary }) => {
  const navigate = useNavigate();
  return (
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
    </>
  );
};
