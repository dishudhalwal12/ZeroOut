import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, Play, Search } from 'lucide-react';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';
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
  days_of_stock: number;
  predicted_stockout_date: string | null;
  risk_level: string;
  model_name: string;
  mae: number | null;
  rmse: number | null;
  reorder_point: number;
  confidence_note: string;
  contributing_factors: string;
}

export const PredictionsPage: React.FC = () => {
  const [predictions, setPredictions] = useState<Prediction[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [riskFilter, setRiskFilter] = useState('');
  const [compareData, setCompareData] = useState<{
    prediction_id: number;
    selected_model: string;
    history_days: number;
    confidence_note: string;
    models: { model: string; mae: number | null; rmse: number | null }[];
  } | null>(null);
  const compareDialogRef = useRef<HTMLDivElement | null>(null);
  useAccessibleDialog(compareDialogRef, compareData !== null, () => setCompareData(null));

  const handleCompare = async (id: number) => {
    try {
      const res = await api.get(`/api/predictions/${id}/compare`);
      setCompareData(res.data);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const loadPredictions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = riskFilter ? `?risk_level=${riskFilter}` : '';
      const res = await api.get(`/api/predictions${params}`);
      setPredictions(res.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [riskFilter]);

  useEffect(() => {
    loadPredictions();
  }, [loadPredictions]);

  const handleRunPredictions = async () => {
    setRunning(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.post('/api/predictions/run', {});
      setPredictions(res.data);
      setSuccess(`Stockout & ML demand forecasting completed for ${res.data.length} facility-medicine pairs.`);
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

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
          <input aria-label="Search predictions"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search facility or medicine..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg focus:ring-2 focus:ring-brand-600 outline-none"
          />
        </div>
        <select
          aria-label="Filter by risk level"
          value={riskFilter}
          onChange={(e) => setRiskFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
        >
          <option value="">All Risk Levels</option>
          <option value="Critical">Critical</option>
          <option value="High">High</option>
          <option value="Medium">Medium</option>
          <option value="Low">Low</option>
        </select>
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
                  <tr key={p.id} className="hover:bg-slate-50/80">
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
                    </td>
                    <td className="py-3 px-4">
                      <p className="font-semibold text-slate-900">{p.days_of_stock} days</p>
                      <p className="text-xs text-slate-600">
                        {p.predicted_stockout_date || 'No stockout in 180d'}
                      </p>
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
                      {p.contributing_factors}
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
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
        >
          <Card className="max-w-lg w-full p-6 space-y-4">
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
          </Card>
        </div>
      )}
    </div>
  );
};
