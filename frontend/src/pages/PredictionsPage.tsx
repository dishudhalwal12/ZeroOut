import React, { useRef, useState } from 'react';
import { Activity, Play, Search } from 'lucide-react';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';
import { useQueryResource } from '../hooks/useQueryResource';
import { api, getErrorMessage } from '../services/api';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
  riskVariant,
} from '../components/UI';

interface Prediction {
  id: number;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  medicine_code: string;
  available_stock: number;
  safety_stock: number;
  predicted_daily_demand: number;
  demand_low?: number | null;
  demand_high?: number | null;
  days_of_stock: number | null;
  dos_low?: number | null;
  dos_high?: number | null;
  predicted_stockout_date: string | null;
  stockout_date_earliest?: string | null;
  stockout_date_latest?: string | null;
  risk_level: string;
  model_name: string;
  mae: number | null;
  rmse: number | null;
  reorder_point: number;
  confidence_note: string;
  contributing_factors: string;
  model_feature_importances?: Record<string, number>;
}

interface CompareData {
  prediction_id: number;
  selected_model: string;
  history_days: number;
  confidence_note: string;
  models: { model: string; mae: number | null; rmse: number | null }[];
  demand_low?: number | null;
  demand_high?: number | null;
  model_feature_importances?: Record<string, number>;
}

function topDrivers(importances: Record<string, number> | undefined, limit = 3): [string, number][] {
  if (!importances) return [];
  return Object.entries(importances)
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit);
}

const DOS_BAR_COLORS: Record<string, string> = {
  Critical: '#dc2626',
  High: '#0f766e',
  Medium: '#b45309',
  Low: '#18181b',
};

function dosUrgencyPct(days: number | null): number {
  if (days == null) return 0;
  return Math.max(4, Math.min(100, Math.round((1 - days / 30) * 100)));
}

export const PredictionsPage: React.FC = () => {
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);

  const [search, setSearch] = useState('');
  const [riskFilter, setRiskFilter] = useState('');
  const [compareData, setCompareData] = useState<CompareData | null>(null);
  const compareDialogRef = useRef<HTMLDivElement | null>(null);
  useAccessibleDialog(compareDialogRef, compareData !== null, () => setCompareData(null));

  const predictionsQuery = useQueryResource<Prediction[]>(
    ['predictions', riskFilter],
    async (signal) => {
      const params = riskFilter ? `?risk_level=${riskFilter}` : '';
      const res = await api.get(`/api/predictions${params}`, { signal });
      return res.data;
    },
  );
  const predictions = predictionsQuery.data ?? [];
  const loading = predictionsQuery.isLoading;

  const handleCompare = async (id: number) => {
    try {
      const res = await api.get(`/api/predictions/${id}/compare`);
      setCompareData(res.data);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const handleRunPredictions = async () => {
    setRunning(true);
    setError(null);
    setSuccess(null);
    try {
      // Async dispatch: POST returns 202 + job_id; poll /status until done.
      await api.post('/api/predictions/run', {});
      for (let attempt = 0; attempt < 100; attempt += 1) {
        const statusRes = await api.get('/api/predictions/status');
        const status = statusRes.data?.status as string | undefined;
        const isRunning = statusRes.data?.is_running as boolean | undefined;
        if (status !== 'running' && status !== 'retrying' && !isRunning) break;
        await new Promise((resolve) => setTimeout(resolve, 300));
      }
      const refreshed = await predictionsQuery.refetch();
      const count = refreshed.data?.length ?? predictions.length;
      setSuccess(`Stockout & ML demand forecasting completed for ${count} facility-medicine pairs.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  const filtered = predictions.filter(
    (p) =>
      p.facility_name.toLowerCase().includes(search.toLowerCase()) ||
      p.medicine_name.toLowerCase().includes(search.toLowerCase()) ||
      p.medicine_code.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Predictive Stockout Intelligence</h1>
          <p className="text-sm text-slate-600">
            Time-series ML demand forecasting (Moving Average, Random Forest, Gradient Boosting) &amp; DOS/ROP risk engine
          </p>
        </div>
        <Button onClick={handleRunPredictions} disabled={running}>
          <Play className="w-4 h-4" />
          {running ? 'Running ML Models...' : 'Run Stockout Analysis'}
        </Button>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}
      {predictionsQuery.isError && !error && !loading && !queryErrorDismissed && (
        <ErrorBanner
          message={getErrorMessage(predictionsQuery.error)}
          onDismiss={() => setQueryErrorDismissed(true)}
        />
      )}

      <Card className="p-4 flex flex-col sm:flex-row sm:flex-wrap gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
          <input aria-label="Search predictions"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search facility or medicine..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg focus:ring-2 focus:ring-brand-700 outline-none"
          />
        </div>
        <select
          aria-label="Filter by risk level"
          value={riskFilter}
          onChange={(e) => {
            setQueryErrorDismissed(false);
            setRiskFilter(e.target.value);
          }}
          className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
        >
          <option value="">All Risk Levels</option>
          <option value="Critical">Critical</option>
          <option value="High">High</option>
          <option value="Medium">Medium</option>
          <option value="Low">Low</option>
        </select>
        <div className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-slate-200 bg-slate-100 p-1" role="group" aria-label="Filter by risk">
          {[
            { value: '', label: 'All' },
            { value: 'Critical', label: 'Critical' },
            { value: 'High', label: 'High' },
            { value: 'Medium', label: 'Medium' },
            { value: 'Low', label: 'Low' },
          ].map((chip) => {
            const active = riskFilter === chip.value;
            return (
              <button
                key={chip.label}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setQueryErrorDismissed(false);
                  setRiskFilter(chip.value);
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2 ${
                  active
                    ? 'bg-brand-800 text-white shadow-sm'
                    : 'text-slate-700 hover:bg-white/70'
                }`}
              >
                {chip.label}
              </button>
            );
          })}
        </div>
      </Card>

      {loading ? (
        <LoadingSpinner label="Loading stockout predictions..." />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No predictions match your filter"
          description="Try clearing the search filter or run the stockout analysis engine."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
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
                {filtered.map((p) => (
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
                            backgroundColor: DOS_BAR_COLORS[p.risk_level] || '#64748b',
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
                      <Button size="sm" variant="outline" onClick={() => handleCompare(p.id)}>
                        Compare
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {compareData && (
        <div
          ref={compareDialogRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby="compare-modal-title"
          tabIndex={-1}
          className="fixed inset-0 z-50 flex items-center justify-center bg-brand-900/60 backdrop-blur-sm p-4"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setCompareData(null);
          }}
        >
          <Card className="max-w-lg w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 id="compare-modal-title" className="text-lg font-semibold text-slate-900">
                ML Model Validation Comparison
              </h3>
              <Button size="sm" variant="outline" onClick={() => setCompareData(null)}>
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
                <h4 className="text-sm font-semibold text-slate-800 mb-1">ML Feature Drivers</h4>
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
      )}
    </div>
  );
};
