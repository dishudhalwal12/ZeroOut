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
        <p className="text-sm font-semibold text-[#F8F8FA]">Ready to Simulate</p>
        <p className="mt-1 text-xs text-[#B4B4BE]">Run a scenario to compare live operations against modeled changes across four levers:</p>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {['Demand Surge', 'Stock Override', 'Supplier Delay', 'Expiry Shift'].map((lever) => (
            <span key={lever} className="rounded-full border border-white/10 bg-[#23232A] px-2.5 py-1 text-xs font-medium text-[#E4E4EA]">{lever}</span>
          ))}
        </div>
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      <Card className="p-4 bg-[#2A2438] border-white/10 flex items-center gap-3">
        <Sliders className="w-5 h-5 text-[#C7B8EA] shrink-0" />
        <p className="text-sm font-medium text-[#C7B8EA]">{result.summary}</p>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {[
          { title: 'Baseline (Live DB)', data: result.original },
          { title: 'Simulated Scenario', data: result.simulated },
        ].map((col) => (
          <Card key={col.title} className={col.title.startsWith('Simulated') ? 'p-5 space-y-3 border-[#C7B8EA] shadow-md' : 'p-5 space-y-3'}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="font-semibold text-[#F8F8FA]">{col.title}</h2>
              <Badge variant={riskVariant(col.data.risk_level)}>{col.data.risk_level} Risk</Badge>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm tabular-nums">
              <div>
                <span className="text-xs text-[#B4B4BE] block">Usable Stock</span>
                <span className="font-bold text-[#F8F8FA]">{col.data.usable_stock} units</span>
              </div>
              <div>
                <span className="text-xs text-[#B4B4BE] block">Daily Demand</span>
                <span className="font-bold text-[#F8F8FA]">{col.data.daily_demand} /day</span>
              </div>
              <div>
                <span className="text-xs text-[#B4B4BE] block">Days of Stock</span>
                <span className="font-bold text-[#F8F8FA]">{col.data.days_of_stock ?? '∞'} days</span>
              </div>
              <div>
                <span className="text-xs text-[#B4B4BE] block">Predicted Stockout</span>
                <span className="font-semibold text-[#F8F8FA]">
                  {col.data.predicted_stockout_date || 'None (180d+)'}
                </span>
              </div>
              <div>
                <span className="text-xs text-[#B4B4BE] block">Reorder Point (ROP)</span>
                <span className="font-semibold text-[#F8F8FA]">{col.data.reorder_point}</span>
              </div>
              <div>
                <span className="text-xs text-[#B4B4BE] block">30d Procurement Need</span>
                <span className="font-bold text-[#C7B8EA]">
                  {col.data.recommended_procurement_qty} units
                </span>
              </div>
            </div>
            <div className="pt-2 border-t border-white/10 text-xs text-[#B4B4BE]">
              {col.data.redistribution_possible ? (
                <span className="text-[#C8E2B1] font-medium">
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
