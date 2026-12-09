import React, { useCallback, useState } from 'react';
import { Check, Play, ShoppingCart, XCircle } from 'lucide-react';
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

interface ProcRec {
  id: number;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  medicine_code: string;
  recommended_quantity: number;
  required_by_date: string | null;
  lead_time_days: number;
  urgency: string;
  estimated_cost: number | null;
  explanation: string;
  status: string;
  purchase_order_id?: number | null;
  supplier_id?: number | null;
}

interface PurchaseOrder {
  id: number;
  facility_name: string;
  supplier_name: string;
  medicine_name: string;
  quantity: number;
  order_date: string;
  expected_delivery_date: string;
  status: string;
}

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
          <h1 className="text-2xl font-bold text-slate-900">Intelligent Procurement Planning</h1>
          <p className="text-sm text-slate-600">
            Forecast-driven purchase recommendations accounting for safety stock, incoming POs, and planned transfers
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Default supplier for PO"
            value={effectiveSupplierId}
            onChange={(e) => setSelectedSupplierId(Number(e.target.value))}
            className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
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
            className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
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
          <Card className="overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center gap-2">
              <ShoppingCart className="w-4 h-4 text-brand-700" />
              <h2 className="text-sm font-semibold text-slate-800">
                Procurement Recommendations ({recs.length})
              </h2>
            </div>
            {recs.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No pending procurement recommendations"
                  description="Click 'Analyze Procurement' to compute order quantities based on forecasted demand."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
                    <tr>
                      <th scope="col" className="py-3 px-4">Medicine &amp; Facility</th>
                      <th scope="col" className="py-3 px-4">Recommended Qty</th>
                      <th scope="col" className="py-3 px-4">Est. Cost</th>
                      <th scope="col" className="py-3 px-4">Required By / Lead Time</th>
                      <th scope="col" className="py-3 px-4">Urgency</th>
                      <th scope="col" className="py-3 px-4">Status</th>
                      <th scope="col" className="py-3 px-4 text-right">Review</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-sm">
                    {recs.map((r) => (
                      <tr key={r.id} className="hover:bg-slate-50/70">
                        <td className="py-3 px-4">
                          <p className="font-semibold text-slate-900">{r.medicine_name}</p>
                          <p className="text-xs text-slate-600">{r.facility_name}</p>
                          <p className="text-[11px] text-slate-600 mt-1 max-w-md">{r.explanation}</p>
                        </td>
                        <td className="py-3 px-4 font-bold text-brand-800">
                          {r.recommended_quantity}
                        </td>
                        <td className="py-3 px-4 font-mono text-xs">
                          {r.estimated_cost ? `₹${r.estimated_cost.toLocaleString()}` : 'N/A'}
                        </td>
                        <td className="py-3 px-4 text-xs">
                          <p className="font-medium">{r.required_by_date || 'Immediate'}</p>
                          <p className="text-slate-600">{r.lead_time_days}d avg lead time</p>
                        </td>
                        <td className="py-3 px-4">
                          <Badge variant={riskVariant(r.urgency)}>{r.urgency}</Badge>
                        </td>
                        <td className="py-3 px-4">
                          <Badge variant={riskVariant(r.status)}>{r.status}</Badge>
                        </td>
                        <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                          {r.status === 'pending' && (
                            <>
                              <Button
                                size="sm"
                                onClick={() => handleRecAction(r.id, 'approve')}
                              >
                                <Check className="w-3.5 h-3.5" />
                                Approve
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => handleRecAction(r.id, 'reject')}
                              >
                                <XCircle className="w-3.5 h-3.5" />
                                Reject
                              </Button>
                            </>
                          )}
                          {r.status === 'approved' && r.purchase_order_id != null && (
                            <Badge variant="low">{`PO #${r.purchase_order_id} linked`}</Badge>
                          )}
                          {r.status === 'approved' && r.purchase_order_id == null && (
                            <Button size="sm" onClick={() => handleCreatePO(r)}>
                              Create PO
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card className="overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50">
              <h2 className="text-sm font-semibold text-slate-800">
                Active &amp; Confirmed Purchase Orders ({pos.length})
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
                  <tr>
                    <th scope="col" className="py-3 px-4">PO #</th>
                    <th scope="col" className="py-3 px-4">Facility</th>
                    <th scope="col" className="py-3 px-4">Medicine</th>
                    <th scope="col" className="py-3 px-4">Supplier</th>
                    <th scope="col" className="py-3 px-4">Qty</th>
                    <th scope="col" className="py-3 px-4">Expected Delivery</th>
                    <th scope="col" className="py-3 px-4">Status</th>
                    <th scope="col" className="py-3 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-sm">
                  {pos.map((po) => (
                    <tr key={po.id}>
                      <td className="py-3 px-4 font-mono text-xs">PO-{po.id}</td>
                      <td className="py-3 px-4 text-xs">{po.facility_name}</td>
                      <td className="py-3 px-4 font-medium">{po.medicine_name}</td>
                      <td className="py-3 px-4 text-xs text-slate-600">{po.supplier_name}</td>
                      <td className="py-3 px-4 font-semibold">{po.quantity}</td>
                      <td className="py-3 px-4 text-xs">{po.expected_delivery_date}</td>
                      <td className="py-3 px-4">
                        <Badge variant={riskVariant(po.status)}>{po.status}</Badge>
                      </td>
                      <td className="py-3 px-4 text-right">
                        {po.status !== 'received' && (
                          <Button size="sm" variant="outline" onClick={() => handleReceivePO(po.id)}>
                            Mark Received
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
};
