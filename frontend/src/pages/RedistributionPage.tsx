import React, { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Play } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { Button, EmptyState, ErrorBanner, LoadingSpinner, SuccessBanner } from '../components/UI';
import { ProposalCard } from '../components/redistribution/ProposalCard';
import type { Proposal } from '../components/redistribution/ProposalCard';
import { RedistributionControls } from '../components/redistribution/RedistributionControls';
import { UnmatchedCriticalPanel } from '../components/redistribution/UnmatchedCriticalPanel';

/** Smart redistribution engine: OR-Tools proposals and unmatched-critical routing. */
export const RedistributionPage: React.FC = () => {
  const navigate = useNavigate();
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);

  const [planningDays, setPlanningDays] = useState(14);
  const [weightUnmet, setWeightUnmet] = useState(10);
  const [weightTransport, setWeightTransport] = useState(1);

  const redistributionQuery = useQueryResource(
    ['redistribution'],
    async (signal) => {
      const [res, critRes] = await Promise.all([
        api.get('/api/redistribution/recommendations', { signal }),
        api.get('/api/predictions?risk_level=Critical', { signal }),
      ]);
      return {
        proposals: res.data as Proposal[],
        critical: critRes.data as {
          id: number; facility_id: number; facility_name: string; medicine_id: number; medicine_name: string; days_of_stock: number | null;
        }[],
      };
    },
  );
  const proposals = redistributionQuery.data?.proposals ?? [];
  const loading = redistributionQuery.isLoading;
  const matchedPairs = new Set(
    proposals.map((p) => `${p.destination_facility_id}-${p.medicine_id}`),
  );
  const unmatchedCritical = (redistributionQuery.data?.critical ?? []).filter(
    (c) => !matchedPairs.has(`${c.facility_id}-${c.medicine_id}`),
  );

  const loadRecommendations = useCallback(async () => {
    invalidateQueryCache('redistribution');
  }, []);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.post('/api/redistribution/analyze', {
        planning_days: planningDays,
        weight_unmet_demand: weightUnmet,
        weight_transport_cost: weightTransport,
        weight_expiry_saving: 3.0,
      });
      loadRecommendations();
      setSuccess(`OR-Tools optimization generated ${res.data.length} validated redistribution proposals.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setAnalyzing(false);
    }
  };

  const handleCreateTransfer = async (p: Proposal) => {
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/transfers', {
        source_facility_id: p.source_facility_id,
        destination_facility_id: p.destination_facility_id,
        medicine_id: p.medicine_id,
        batch_id: p.batch_id,
        quantity: p.recommended_quantity,
        transportation_time_days: p.estimated_transport_days,
      });
      setSuccess(
        `Transfer proposal created for ${p.recommended_quantity} units of ${p.medicine_name}. Go to Transfer Management for human approval.`
      );
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Smart Resource Redistribution Engine</h1>
          <p className="text-sm text-[#B4B4BE]">
            OR-Tools constrained optimization matching surplus hubs with shortage facilities while enforcing safety stock &amp; expiry rules
          </p>
        </div>
        <Button onClick={handleAnalyze} disabled={analyzing}>
          <Play className="w-4 h-4" />
          {analyzing ? 'Optimizing Network...' : 'Run Redistribution Optimization'}
        </Button>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {redistributionQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(redistributionQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      <RedistributionControls
        planningDays={planningDays}
        onPlanningDaysChange={setPlanningDays}
        weightUnmet={weightUnmet}
        onWeightUnmetChange={setWeightUnmet}
        weightTransport={weightTransport}
        onWeightTransportChange={setWeightTransport}
      />

      {loading ? (
        <LoadingSpinner label="Loading redistribution proposals..." />
      ) : proposals.length === 0 ? (
        <EmptyState
          title="No redistribution proposals yet"
          description="Click 'Run Redistribution Optimization' to match surplus facilities with predicted shortages."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4">
          {proposals.map((p, idx) => (
            <ProposalCard key={p.id || idx} proposal={p} onCreateTransfer={(prop) => void handleCreateTransfer(prop)} />
          ))}
        </div>
      )}

      {!loading && unmatchedCritical.length > 0 && (
        <UnmatchedCriticalPanel unmatchedCritical={unmatchedCritical} onOpenProcurement={() => navigate('/procurement')} />
      )}
    </div>
  );
};
