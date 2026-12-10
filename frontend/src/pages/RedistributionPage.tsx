import React, { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, CheckCircle, Play, ShoppingCart, Truck } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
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

interface Proposal {
  id: number | null;
  source_facility_id: number;
  source_facility_name: string;
  destination_facility_id: number;
  destination_facility_name: string;
  medicine_id: number;
  medicine_name: string;
  batch_id: number;
  batch_number: string;
  batch_expiry_date: string;
  recommended_quantity: number;
  distance_km: number;
  estimated_transport_days: number;
  donor_stock_before: number;
  donor_stock_after: number;
  donor_safety_stock: number;
  receiver_stock_before: number;
  receiver_stock_after: number;
  expiry_validation: string;
  expected_benefit: string;
  validation_status: string;
  reason: string;
  priority: string;
  status: string;
}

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
          <h1 className="text-2xl font-bold text-slate-900">Smart Resource Redistribution Engine</h1>
          <p className="text-sm text-slate-600">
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

      <Card className="p-4 grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div>
          <label htmlFor="redist-planning-days" className="block text-xs font-semibold text-slate-700 mb-1">
            Planning Horizon (Days)
          </label>
          <input id="redist-planning-days" aria-label="Planning horizon in days"
            type="number"
            min={7}
            max={90}
            value={planningDays}
            onChange={(e) => setPlanningDays(Number(e.target.value))}
            className="w-full px-3 py-1.5 text-sm border border-slate-500 rounded-lg bg-white"
          />
        </div>
        <div>
          <label htmlFor="redist-unmet-weight" className="block text-xs font-semibold text-slate-700 mb-1">
            Unmet Demand Penalty Weight
          </label>
          <input id="redist-unmet-weight" aria-label="Unmet demand penalty weight"
            type="number"
            min={1}
            max={50}
            value={weightUnmet}
            onChange={(e) => setWeightUnmet(Number(e.target.value))}
            className="w-full px-3 py-1.5 text-sm border border-slate-500 rounded-lg bg-white"
          />
        </div>
        <div>
          <label htmlFor="redist-transport-weight" className="block text-xs font-semibold text-slate-700 mb-1">
            Transport Distance Weight
          </label>
          <input id="redist-transport-weight" aria-label="Transport distance weight"
            type="number"
            min={0}
            max={20}
            value={weightTransport}
            onChange={(e) => setWeightTransport(Number(e.target.value))}
            className="w-full px-3 py-1.5 text-sm border border-slate-500 rounded-lg bg-white"
          />
        </div>
      </Card>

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
            <Card key={p.id || idx} className="p-5">
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                <div className="space-y-2 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={riskVariant(p.priority)}>{p.priority.toUpperCase()}</Badge>
                    <span className="font-bold text-slate-900">{p.medicine_name}</span>
                    <span className="text-xs text-slate-600">
                      Batch: <code className="bg-slate-100 px-1.5 py-0.5 rounded tabular-nums">{p.batch_number}</code> (Exp: {p.batch_expiry_date})
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-brand-800">
                    <span>{p.source_facility_name}</span>
                    <span aria-hidden="true" className="flex h-6 w-6 items-center justify-center rounded-full border border-slate-200 bg-white shadow-sm">
                      <ArrowRight className="w-3.5 h-3.5 text-slate-700" />
                    </span>
                    <span>{p.destination_facility_name}</span>
                    <Badge variant="navy">{p.recommended_quantity} units</Badge>
                    <span className="text-xs text-slate-600">
                      ({p.distance_km} km · ~{p.estimated_transport_days} days transit)
                    </span>
                  </div>

                  <p className="text-xs text-slate-600">{p.reason}</p>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 text-xs">
                    <div className="p-2.5 rounded-xl bg-white/70 border border-slate-200">
                      <span className="text-slate-600 block">Donor Stock Impact</span>
                      <span className="font-semibold text-slate-800">
                        {p.donor_stock_before} → {p.donor_stock_after} units
                      </span>
                      <span className="text-[11px] text-emerald-700 block">
                        Safe (&ge; {p.donor_safety_stock} safety stock)
                      </span>
                    </div>
                    <div className="p-2.5 rounded-xl bg-white/70 border border-slate-200">
                      <span className="text-slate-600 block">Receiver Stock Impact</span>
                      <span className="font-semibold text-slate-800">
                        {p.receiver_stock_before} → {p.receiver_stock_after} units
                      </span>
                      <span className="text-[11px] text-accent-700 block">{p.expected_benefit}</span>
                    </div>
                    <div className="p-2.5 rounded-xl bg-white/70 border border-slate-200">
                      <span className="text-slate-600 block">Expiry &amp; Validation</span>
                      <span className="font-semibold text-emerald-700 flex items-center gap-1">
                        <CheckCircle className="w-3.5 h-3.5" />
                        {p.validation_status}
                      </span>
                      <span className="text-[11px] text-slate-600 block">{p.expiry_validation}</span>
                    </div>
                  </div>
                </div>

                <div className="shrink-0">
                  <Button onClick={() => handleCreateTransfer(p)}>
                    <Truck className="w-4 h-4" />
                    Create Transfer Proposal
                  </Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {!loading && unmatchedCritical.length > 0 && (
        <Card className="p-5 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-red-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Critical Shortages Without Safe Network Donor ({unmatchedCritical.length}) — Procurement Recommended
              </h2>
            </div>
            <Button size="sm" variant="outline" onClick={() => navigate('/procurement')}>
              <ShoppingCart className="w-3.5 h-3.5" />
              Open Procurement Planning
            </Button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
            {unmatchedCritical.slice(0, 6).map((c) => (
              <div key={c.id} className="rounded-r-xl rounded-l-sm border border-slate-200 border-l-4 border-l-red-600 bg-white p-2.5 shadow-sm">
                <p className="font-semibold text-slate-900">{c.medicine_name}</p>
                <p className="text-slate-600">{c.facility_name}</p>
                <p className="mt-0.5 inline-block rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-red-700">{c.days_of_stock ?? '∞'} days of stock left</p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
};
