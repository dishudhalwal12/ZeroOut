import React from 'react';
import { Button, Card } from '../UI';
import { formatMetric, friendlyTopDrivers } from '../../pages/predictionTypes';
import type { CompareData } from '../../pages/predictionTypes';

interface ModelComparisonModalProps {
  compareData: CompareData;
  dialogRef: React.Ref<HTMLDivElement>;
  onClose: () => void;
}

/** ML model validation comparison dialog (MA vs RF vs GB + feature drivers). */
export const ModelComparisonModal: React.FC<ModelComparisonModalProps> = ({ compareData, dialogRef, onClose }) => {
  const drivers = friendlyTopDrivers(compareData.model_feature_importances, 6);
  const maxDriver = drivers[0]?.[1] ?? 1;
  return (
  <div
    ref={dialogRef}
    role="dialog"
    aria-modal="true"
    aria-labelledby="compare-modal-title"
    tabIndex={-1}
    className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm p-4"
    onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}
  >
    <Card className="max-w-lg w-full p-6 space-y-4 shadow-2xl">
      <div className="flex items-center justify-between">
        <h2 id="compare-modal-title" className="text-lg font-semibold text-[#F8F8FA]">
          ML Model Validation Comparison
        </h2>
        <Button size="sm" variant="outline" onClick={onClose}>
          Close
        </Button>
      </div>
      <p className="text-xs text-[#B4B4BE]">
        History: <strong>{compareData.history_days} days</strong> · Selected:{' '}
        <strong>{compareData.selected_model}</strong>
      </p>
      <p className="text-xs text-[#B4B4BE]">{compareData.confidence_note}</p>
      {compareData.demand_low != null && compareData.demand_high != null && (
        <p className="text-xs text-[#B4B4BE]">
          80% uncertainty band: <strong>{compareData.demand_low}–{compareData.demand_high} units/day</strong>
        </p>
      )}
      <table className="w-full text-left border-collapse text-sm">
        <caption className="sr-only">Model validation comparison (MAE and RMSE by model)</caption>
        <thead className="bg-[#23232A] border-b border-white/10 text-xs uppercase text-[#B4B4BE]">
          <tr>
            <th scope="col" className="py-2 px-3">Model</th>
            <th scope="col" className="py-2 px-3">MAE</th>
            <th scope="col" className="py-2 px-3">RMSE</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/10">
          {compareData.models.map((m) => (
            <tr key={m.model} className={m.model === compareData.selected_model ? 'bg-[#2A2438] font-semibold' : ''}>
              <td className="py-2 px-3">{m.model}</td>
              <td className="py-2 px-3 font-mono text-xs">{formatMetric(m.mae)}</td>
              <td className="py-2 px-3 font-mono text-xs">{formatMetric(m.rmse)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {drivers.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold text-[#F8F8FA] mb-1">ML Feature Drivers</h3>
          <p className="text-[11px] text-[#B4B4BE] mb-2">
            Winning model&apos;s real feature importances (deterministic supply-chain
            rules are listed separately in the Contributing Factors column).
          </p>
          <ul className="space-y-2">
            {drivers.map(([label, value]) => (
              <li key={label} className="flex items-center gap-3 text-xs">
                <span className="w-44 shrink-0 text-[#E4E4EA]">{label}</span>
                <span aria-hidden="true" className="h-2 flex-1 overflow-hidden rounded-full bg-[#242429]">
                  <span
                    className="block h-full rounded-full bg-[#C7B8EA]"
                    style={{ width: `${Math.max(4, Math.round((value / maxDriver) * 100))}%` }}
                  />
                </span>
                <strong className="w-10 shrink-0 text-right tabular-nums text-[#F8F8FA]">{Math.round(value * 100)}%</strong>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  </div>
  );
};
