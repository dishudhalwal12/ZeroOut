import React from 'react';
import { Sliders } from 'lucide-react';
import { Badge, Card, riskVariant } from '../UI';

export interface SimMetrics {
  usable_stock: number;
  daily_demand: number;
  days_of_stock: number | null;
  demand_source?: string;
  predicted_stockout_date: string | null;
  risk_level: string;
  reorder_point: number;
  recommended_procurement_qty: number;
  redistribution_possible: boolean;
  suggested_transfer_qty: number;
  suggested_donor_facility: string | null;
  expiring_within_30d_qty: number;
}

export interface SimResponse {
  facility_name: string;
  medicine_name: string;
  original: SimMetrics;
  simulated: SimMetrics;
  delta_days_of_stock: number | null;
  delta_procurement_qty: number;
  summary: string;
}

interface SimulationResultsPanelProps {
  result: SimResponse | null;
}

/** Baseline-vs-simulated comparison panel (or the ready-to-simulate prompt). */
export const SimulationResultsPanel: React.FC<SimulationResultsPanelProps> = ({ result }) => {
  if (!result) {
    return (
      <Card className="p-5">
        <p className="text-sm font-semibold text-slate-900">Ready to Simulate</p>
        <p className="mt-1 text-xs text-slate-600">Run a scenario to compare live operations against modeled changes across four levers:</p>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {['Demand Surge', 'Stock Override', 'Supplier Delay', 'Expiry Shift'].map((lever) => (
            <span key={lever} className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">{lever}</span>
          ))}
        </div>
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      <Card className="p-4 bg-brand-50 border-brand-200 flex items-center gap-3">
        <Sliders className="w-5 h-5 text-brand-800 shrink-0" />
        <p className="text-sm font-medium text-brand-900">{result.summary}</p>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {[
          { title: 'Baseline (Live DB)', data: result.original },
          { title: 'Simulated Scenario', data: result.simulated },
        ].map((col) => (
          <Card key={col.title} className={col.title.startsWith('Simulated') ? 'p-5 space-y-3 border-brand-800/60 shadow-md' : 'p-5 space-y-3'}>
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h2 className="font-semibold text-slate-900">{col.title}</h2>
              <Badge variant={riskVariant(col.data.risk_level)}>{col.data.risk_level} Risk</Badge>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm tabular-nums">
              <div>
                <span className="text-xs text-slate-600 block">Usable Stock</span>
                <span className="font-bold text-slate-900">{col.data.usable_stock} units</span>
              </div>
              <div>
                <span className="text-xs text-slate-600 block">Daily Demand</span>
                <span className="font-bold text-slate-900">{col.data.daily_demand} /day</span>
              </div>
              <div>
                <span className="text-xs text-slate-600 block">Days of Stock</span>
                <span className="font-bold text-slate-900">{col.data.days_of_stock ?? '∞'} days</span>
              </div>
              <div>
                <span className="text-xs text-slate-600 block">Predicted Stockout</span>
                <span className="font-semibold text-slate-900">
                  {col.data.predicted_stockout_date || 'None (180d+)'}
                </span>
              </div>
              <div>
                <span className="text-xs text-slate-600 block">Reorder Point (ROP)</span>
                <span className="font-semibold text-slate-900">{col.data.reorder_point}</span>
              </div>
              <div>
                <span className="text-xs text-slate-600 block">30d Procurement Need</span>
                <span className="font-bold text-brand-800">
                  {col.data.recommended_procurement_qty} units
                </span>
              </div>
            </div>
            <div className="pt-2 border-t border-slate-100 text-xs text-slate-600">
              {col.data.redistribution_possible ? (
                <span className="text-emerald-700 font-medium">
                  Redistribution available: +{col.data.suggested_transfer_qty} units from{' '}
                  {col.data.suggested_donor_facility}
                </span>
              ) : (
                <span>No eligible donor surplus available; procurement recommended.</span>
              )}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
};
