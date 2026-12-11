import React, { useRef, useState } from 'react';
import { Play } from 'lucide-react';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';
import { usePredictionJobPoller } from '../hooks/usePredictionJobPoller';
import { useQueryResource } from '../hooks/useQueryResource';
import { ModelComparisonModal } from '../components/predictions/ModelComparisonModal';
import { PredictionFilters } from '../components/predictions/PredictionFilters';
import { PredictionTable } from '../components/predictions/PredictionTable';
import { api, getErrorMessage } from '../services/api';
import {
  Button,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from '../components/UI';
import type { CompareData, Prediction } from './predictionTypes';

/** Predictive stockout intelligence: ML forecasts, DOS/ROP risk, model comparison. */
export const PredictionsPage: React.FC = () => {
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [search, setSearch] = useState('');
  const [riskFilter, setRiskFilter] = useState('');
  const [compareData, setCompareData] = useState<CompareData | null>(null);
  const compareDialogRef = useRef<HTMLDivElement | null>(null);
  useAccessibleDialog(compareDialogRef, compareData !== null, () => setCompareData(null));
  const { running, runPredictionJob } = usePredictionJobPoller();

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
    setError(null);
    setSuccess(null);
    try {
      const count = await runPredictionJob(async () => {
        const refreshed = await predictionsQuery.refetch();
        return refreshed.data?.length ?? predictions.length;
      });
      setSuccess(`Stockout & ML demand forecasting completed for ${count} facility-medicine pairs.`);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const handleRiskFilterChange = (value: string) => {
    setQueryErrorDismissed(false);
    setRiskFilter(value);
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
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Predictive Stockout Intelligence</h1>
          <p className="text-sm text-[#B4B4BE]">
            Time-series ML demand forecasting (Moving Average, Random Forest, Gradient Boosting) &amp; DOS/ROP risk engine
          </p>
        </div>
        <Button onClick={() => void handleRunPredictions()} disabled={running}>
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

      <PredictionFilters
        search={search}
        onSearchChange={setSearch}
        riskFilter={riskFilter}
        onRiskFilterChange={handleRiskFilterChange}
      />

      {loading ? (
        <LoadingSpinner label="Loading stockout predictions..." />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No predictions match your filter"
          description="Try clearing the search filter or run the stockout analysis engine."
        />
      ) : (
        <PredictionTable predictions={filtered} onCompare={(id) => void handleCompare(id)} />
      )}

      {compareData && (
        <ModelComparisonModal
          compareData={compareData}
          dialogRef={compareDialogRef}
          onClose={() => setCompareData(null)}
        />
      )}
    </div>
  );
};
