import React from 'react';
import { Activity } from 'lucide-react';
import { Badge, Button, Card, riskVariant } from '../UI';
import { dosUrgencyPct, topDrivers } from '../../pages/predictionTypes';
import { CHART_FALLBACK_COLOR, RISK_COLORS } from '../../constants/charts';
import type { Prediction } from '../../pages/predictionTypes';

interface PredictionTableProps {
  predictions: Prediction[];
  onCompare: (id: number) => void;
}

/** Stockout predictions table: demand/DOS uncertainty, ROP, risk, ML drivers. */
export const PredictionTable: React.FC<PredictionTableProps> = ({ predictions, onCompare }) => (
  <Card className="overflow-hidden">
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <caption className="sr-only">Stockout predictions by facility and medicine</caption>
        <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
          <tr>
            <th scope="col" className="py-3 px-4">Facility &amp; Medicine</th>
            <th scope="col" className="py-3 px-4">Usable / Safety</th>
            <th scope="col" className="py-3 px-4">Daily Demand</th>
            <th scope="col" className="py-3 px-4">DOS &amp; Stockout</th>
            <th scope="col" className="py-3 px-4">ROP</th>
            <th scope="col" className="py-3 px-4">Risk</th>
            <th scope="col" className="py-3 px-4">Selected Model &amp; Metrics</th>
            <th scope="col" className="py-3 px-4">Contributing Factors</th>
            <th scope="col" className="py-3 px-4 text-right">Compare</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 text-sm">
          {predictions.map((p) => (
            <tr key={p.id} className="hover:bg-slate-50/70">
              <td className="py-3 px-4">
                <p className="font-semibold text-slate-900">{p.medicine_name}</p>
                <p className="text-xs text-slate-600">{p.facility_name}</p>
              </td>
              <td className="py-3 px-4 font-mono text-xs">
                <span className="font-semibold text-slate-900">{p.available_stock}</span> /{' '}
                <span className="text-slate-600">{p.safety_stock}</span>
              </td>
              <td className="py-3 px-4 font-mono text-xs">
                {p.predicted_daily_demand} /day
                {p.demand_low != null && p.demand_high != null && (
                  <span className="block text-[10px] text-slate-600">
                    80% band: {p.demand_low}–{p.demand_high}/day
                  </span>
                )}
              </td>
              <td className="py-3 px-4">
                <p className="font-semibold text-slate-900">{p.days_of_stock ?? '∞'} days</p>
                <p className="text-xs text-slate-600">
                  {p.predicted_stockout_date || 'No stockout in 180d'}
                </p>
                {p.dos_low != null && p.dos_high != null && (
                  <p className="text-[10px] text-slate-600">
                    DOS range: {p.dos_low}–{p.dos_high} days
                    {p.stockout_date_earliest && p.stockout_date_latest
                      ? ` · stockout ${p.stockout_date_earliest} to ${p.stockout_date_latest}`
                      : ''}
                  </p>
                )}
                <div aria-hidden="true" className="mt-1.5 h-1.5 w-24 overflow-hidden rounded-full bg-slate-200">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${dosUrgencyPct(p.days_of_stock)}%`,
                      backgroundColor: RISK_COLORS[p.risk_level] || CHART_FALLBACK_COLOR,
                    }}
                  />
                </div>
              </td>
              <td className="py-3 px-4 font-mono text-xs">{p.reorder_point}</td>
              <td className="py-3 px-4">
                <Badge variant={riskVariant(p.risk_level)}>{p.risk_level}</Badge>
              </td>
              <td className="py-3 px-4 text-xs">
                <p className="font-medium text-brand-800 flex items-center gap-1">
                  <Activity className="w-3.5 h-3.5" />
                  {p.model_name}
                </p>
                <p className="text-slate-600 mt-0.5">
                  {p.mae !== null ? `MAE: ${p.mae} | RMSE: ${p.rmse}` : p.confidence_note}
                </p>
              </td>
              <td className="py-3 px-4 text-xs text-slate-600 max-w-xs">
                <span className="block font-semibold text-slate-700">Supply-chain rules:</span>
                <span className="block">{p.contributing_factors}</span>
                {topDrivers(p.model_feature_importances).length > 0 && (
                  <span className="mt-2 block">
                    <span className="font-semibold text-slate-700">ML feature drivers:</span>
                    <span className="mt-1 flex flex-wrap gap-1">
                      {topDrivers(p.model_feature_importances).map(([name, value]) => (
                        <span key={name} className="rounded-full border border-slate-200 bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-slate-700">{name} ({Math.round(value * 100)}%)</span>
                      ))}
                    </span>
                  </span>
                )}
              </td>
              <td className="py-3 px-4 text-right">
                <Button size="sm" variant="outline" onClick={() => onCompare(p.id)}>
                  Compare
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </Card>
);
