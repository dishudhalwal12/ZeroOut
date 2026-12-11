import React, { useCallback, useState } from 'react';
import { Play } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { Button, ErrorBanner, LoadingSpinner, SuccessBanner } from '../components/UI';
import { ProcurementRecommendationsTable } from '../components/procurement/ProcurementRecommendationsTable';
import type { ProcRec } from '../components/procurement/ProcurementRecommendationsTable';
import { PurchaseOrdersTable } from '../components/procurement/PurchaseOrdersTable';
import type { PurchaseOrder } from '../components/procurement/PurchaseOrdersTable';

/** Intelligent procurement planning: recommendations, PO creation, and receipt. */
export const ProcurementPage: React.FC = () => {
  const [selectedSupplierId, setSelectedSupplierId] = useState<number>(1);
  const [planningDays, setPlanningDays] = useState(30);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const procurementQuery = useQueryResource(
    ['procurement'],
    async (signal) => {
      const [recRes, poRes, supRes] = await Promise.all([
        api.get('/api/procurement/recommendations', { signal }),
        api.get('/api/purchase-orders', { signal }),
        api.get('/api/suppliers', { signal }),
      ]);
      return {
        recs: recRes.data as ProcRec[],
        pos: poRes.data as PurchaseOrder[],
        suppliers: supRes.data as { id: number; supplier_name: string; average_lead_time_days: number }[],
      };
    },
  );
  const recs = procurementQuery.data?.recs ?? [];
  const pos = procurementQuery.data?.pos ?? [];
  const suppliers = procurementQuery.data?.suppliers ?? [];
  const loading = procurementQuery.isLoading;
  const effectiveSupplierId = suppliers.some((s) => s.id === selectedSupplierId)
    ? selectedSupplierId
    : suppliers[0]?.id ?? selectedSupplierId;

  const loadData = useCallback(async () => {
    invalidateQueryCache('procurement');
  }, []);

  const handleCreatePO = async (r: ProcRec) => {
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/purchase-orders', {
        facility_id: r.facility_id,
        supplier_id: effectiveSupplierId,
        medicine_id: r.medicine_id,
        quantity: r.recommended_quantity,
      });
      setSuccess(`Created Purchase Order for ${r.recommended_quantity} units of ${r.medicine_name}.`);
      loadData();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };


  const handleAnalyze = async () => {
    setAnalyzing(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.post('/api/procurement/analyze', {
        planning_period_days: planningDays,
      });
      loadData();
      setSuccess(`Generated ${res.data.length} procurement recommendations for ${planningDays}-day planning horizon.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setAnalyzing(false);
    }
  };

  const handleRecAction = async (id: number, action: 'approve' | 'reject') => {
    setError(null);
    setSuccess(null);
    try {
      await api.post(`/api/procurement/recommendations/${id}/${action}`);
      setSuccess(`Procurement recommendation #${id} ${action === 'approve' ? 'approved' : 'rejected'}.`);
      loadData();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const handleReceivePO = async (id: number) => {
    setError(null);
    setSuccess(null);
    try {
      await api.post(`/api/purchase-orders/${id}/receive`);
      setSuccess(`Purchase Order #${id} received and added to facility inventory.`);
      loadData();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Intelligent Procurement Planning</h1>
          <p className="text-sm text-[#B4B4BE]">
            Forecast-driven purchase recommendations accounting for safety stock, incoming POs, and planned transfers
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Default supplier for PO"
            value={effectiveSupplierId}
            onChange={(e) => setSelectedSupplierId(Number(e.target.value))}
            className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
          >
            {suppliers.map((s) => (
              <option key={s.id} value={s.id}>
                {s.supplier_name} ({s.average_lead_time_days}d)
              </option>
            ))}
          </select>
          <select
            aria-label="Planning period days"
            value={planningDays}
            onChange={(e) => setPlanningDays(Number(e.target.value))}
            className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
          >
            <option value={14}>14-Day Horizon</option>
            <option value={30}>30-Day Horizon</option>
            <option value={60}>60-Day Horizon</option>
          </select>
          <Button onClick={handleAnalyze} disabled={analyzing}>
            <Play className="w-4 h-4" />
            {analyzing ? 'Calculating...' : 'Analyze Procurement'}
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {procurementQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(procurementQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {loading ? (
        <LoadingSpinner label="Loading procurement recommendations..." />
      ) : (
        <>
          <ProcurementRecommendationsTable recs={recs} onRecAction={(id, action) => void handleRecAction(id, action)} onCreatePO={(r) => void handleCreatePO(r)} />

          <PurchaseOrdersTable pos={pos} onReceivePO={(id) => void handleReceivePO(id)} />
        </>
      )}
    </div>
  );
};
