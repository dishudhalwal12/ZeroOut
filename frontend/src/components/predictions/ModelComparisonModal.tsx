import React from 'react';
import { Button, Card } from '../UI';
import { topDrivers } from '../../pages/predictionTypes';
import type { CompareData } from '../../pages/predictionTypes';

interface ModelComparisonModalProps {
  compareData: CompareData;
  dialogRef: React.Ref<HTMLDivElement>;
  onClose: () => void;
}

/** ML model validation comparison dialog (MA vs RF vs GB + feature drivers). */
export const ModelComparisonModal: React.FC<ModelComparisonModalProps> = ({ compareData, dialogRef, onClose }) => (
  <div
    ref={dialogRef}
    role="dialog"
    aria-modal="true"
    aria-labelledby="compare-modal-title"
    tabIndex={-1}
    className="fixed inset-0 z-50 flex items-center justify-center bg-brand-900/60 backdrop-blur-sm p-4"
    onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}
  >
    <Card className="max-w-lg w-full p-6 space-y-4 shadow-2xl">
      <div className="flex items-center justify-between">
        <h2 id="compare-modal-title" className="text-lg font-semibold text-slate-900">
          ML Model Validation Comparison
        </h2>
        <Button size="sm" variant="outline" onClick={onClose}>
          Close
        </Button>
      </div>
      <p className="text-xs text-slate-600">
        History: <strong>{compareData.history_days} days</strong> · Selected:{' '}
        <strong>{compareData.selected_model}</strong>
      </p>
      <p className="text-xs text-slate-600">{compareData.confidence_note}</p>
      {compareData.demand_low != null && compareData.demand_high != null && (
        <p className="text-xs text-slate-600">
          80% uncertainty band: <strong>{compareData.demand_low}–{compareData.demand_high} units/day</strong>
        </p>
      )}
      <table className="w-full text-left border-collapse text-sm">
        <caption className="sr-only">Model validation comparison (MAE and RMSE by model)</caption>
        <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-600">
          <tr>
            <th scope="col" className="py-2 px-3">Model</th>
            <th scope="col" className="py-2 px-3">MAE</th>
            <th scope="col" className="py-2 px-3">RMSE</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {compareData.models.map((m) => (
            <tr key={m.model} className={m.model === compareData.selected_model ? 'bg-brand-50/70 font-semibold' : ''}>
              <td className="py-2 px-3">{m.model}</td>
              <td className="py-2 px-3 font-mono text-xs">{m.mae ?? 'N/A'}</td>
              <td className="py-2 px-3 font-mono text-xs">{m.rmse ?? 'N/A'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {topDrivers(compareData.model_feature_importances, 6).length > 0 && (
        <div>
          <h3 className="text-sm font-semibold text-slate-800 mb-1">ML Feature Drivers</h3>
          <p className="text-[11px] text-slate-600 mb-1">
            Winning model&apos;s real feature importances (deterministic supply-chain
            rules are listed separately in the Contributing Factors column).
          </p>
          <ul className="text-xs text-slate-700 space-y-0.5">
            {topDrivers(compareData.model_feature_importances, 6).map(([name, value]) => (
              <li key={name}>
                {name}: <strong>{Math.round(value * 100)}%</strong>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  </div>
);
