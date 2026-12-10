import React, { useCallback, useState } from 'react';
import { Flame, Hourglass, OctagonAlert, Plus, Search, ShieldCheck, Trash2 } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  StatCard,
  SuccessBanner,
  riskVariant,
} from '../components/UI';

interface AtRiskBatch {
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  quantity: number;
  expiry_date: string;
  days_remaining: number;
  expiry_category: string;
  expected_consumed_before_expiry: number;
  quantity_at_risk: number;
  recommended_action: string;
  action_rationale: string;
  demand_source?: string;
  storage_requirements: string;
}

const ACTION_LABELS: Record<string, string> = {
  DISPOSE_EXPIRED: 'Dispose expired',
  URGENT_REDISTRIBUTE: 'Urgent redistribute',
  PRIORITIZE_FEFO_DISPENSE: 'Prioritize FEFO',
  REDUCE_REORDER_AND_MONITOR: 'Reduce reorder',
  SAFE_HOLD: 'Safe hold',
};

function actionVariant(action: string): 'critical' | 'high' | 'medium' | 'low' | 'neutral' {
  if (action === 'DISPOSE_EXPIRED') return 'critical';
  if (action === 'URGENT_REDISTRIBUTE') return 'high';
  if (action === 'PRIORITIZE_FEFO_DISPENSE') return 'medium';
  if (action === 'REDUCE_REORDER_AND_MONITOR') return 'low';
  return 'neutral';
}

interface InventoryOption {
  id: number;
  facility_name: string;
  medicine_name: string;
}

export const ExpiryPage: React.FC = () => {
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AtRiskBatch | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [showAddBatch, setShowAddBatch] = useState(false);
  const [batchForm, setBatchForm] = useState({
    inventory_id: '',
    batch_number: '',
    quantity: 50,
    expiry_date: '',
    storage_requirements: 'Room Temperature (15-25C)',
  });

  const expiryQuery = useQueryResource(
    ['expiry-overview'],
    async (signal) => {
      const [res, invRes] = await Promise.all([
        api.get('/api/expiry/overview', { signal }),
        api.get('/api/inventory?limit=1000', { signal }),
      ]);
      return {
        overview: res.data as {
          counts: Record<string, number>;
          units: Record<string, number>;
          total_batches: number;
          at_risk_batches: AtRiskBatch[];
        },
        inventories: invRes.data as InventoryOption[],
      };
    },
  );
  const overview = expiryQuery.data?.overview ?? null;
  const inventories = expiryQuery.data?.inventories ?? [];
  const loading = expiryQuery.isLoading;

  const loadData = useCallback(async () => {
    invalidateQueryCache('expiry-overview');
  }, []);

  const handleAddBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/batches', {
        ...batchForm,
        inventory_id: Number(batchForm.inventory_id),
        quantity: Number(batchForm.quantity),
      });
      setSuccess(`Added batch ${batchForm.batch_number} to inventory.`);
      setShowAddBatch(false);
      setBatchForm({
        inventory_id: '',
        batch_number: '',
        quantity: 50,
        expiry_date: '',
        storage_requirements: 'Room Temperature (15-25C)',
      });
      loadData();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const handleDeleteBatch = async () => {
    if (!deleteTarget) return;
    setActionBusy(true);
    try {
      await api.delete(`/api/batches/${deleteTarget.batch_id}`);
      setSuccess(`Removed batch ${deleteTarget.batch_number} from inventory.`);
      setDeleteTarget(null);
      loadData();
    } catch (err) {
      setError(getErrorMessage(err));
      setDeleteTarget(null);
    } finally {
      setActionBusy(false);
    }
  };

  if (loading && !overview) return <LoadingSpinner label="Analyzing FEFO batch expiry..." />;

  const items = (overview?.at_risk_batches || []).filter((b) => {
    const matchesSearch =
      b.medicine_name.toLowerCase().includes(search.toLowerCase()) ||
      b.facility_name.toLowerCase().includes(search.toLowerCase()) ||
      b.batch_number.toLowerCase().includes(search.toLowerCase());
    const matchesCat = !categoryFilter || b.expiry_category === categoryFilter;
    return matchesSearch && matchesCat;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Batch &amp; Expiry Intelligence (FEFO)</h1>
          <p className="text-sm text-slate-600">
            First-Expiry-First-Out consumption projection, wastage risk detection, and cold-chain tracking
          </p>
        </div>
        <Button onClick={() => setShowAddBatch((v) => !v)}>
          <Plus className="w-4 h-4" />
          Add Batch
        </Button>
      </div>

      {showAddBatch && (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-800 mb-3">Register Medicine Batch</h2>
          <form onSubmit={handleAddBatch} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label htmlFor="batch-inventory" className="block text-xs font-semibold text-slate-700 mb-1">Facility &amp; Medicine</label>
            <select
              id="batch-inventory"
              required
              aria-label="Select Facility and Medicine"
              value={batchForm.inventory_id}
              onChange={(e) => setBatchForm({ ...batchForm, inventory_id: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
            >
              <option value="">Select Facility &amp; Medicine...</option>
              {inventories.map((inv) => (
                <option key={inv.id} value={inv.id}>
                  {inv.facility_name} — {inv.medicine_name}
                </option>
              ))}
            </select>
            </div>
            <div>
              <label htmlFor="batch-number" className="block text-xs font-semibold text-slate-700 mb-1">Batch Number</label>
            <input
              id="batch-number"
              required
              aria-label="Batch Number"
              placeholder="Batch Number (e.g. BATCH-2026-01)"
              value={batchForm.batch_number}
              onChange={(e) => setBatchForm({ ...batchForm, batch_number: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg w-full"
            />
            </div>
            <div>
              <label htmlFor="batch-quantity" className="block text-xs font-semibold text-slate-700 mb-1">Batch Quantity</label>
            <input
              id="batch-quantity"
              type="number"
              min={1}
              required
              aria-label="Batch Quantity"
              placeholder="Quantity"
              value={batchForm.quantity}
              onChange={(e) => setBatchForm({ ...batchForm, quantity: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg w-full"
            />
            </div>
            <div>
              <label htmlFor="batch-expiry-date" className="block text-xs font-semibold text-slate-700 mb-1">Batch Expiry Date</label>
            <input
              id="batch-expiry-date"
              type="date"
              required
              aria-label="Batch Expiry Date"
              value={batchForm.expiry_date}
              onChange={(e) => setBatchForm({ ...batchForm, expiry_date: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg w-full"
            />
            </div>
            <div>
              <label htmlFor="batch-storage" className="block text-xs font-semibold text-slate-700 mb-1">Storage Requirements</label>
            <input
              id="batch-storage"
              required
              aria-label="Storage Requirements"
              placeholder="Storage Requirements"
              value={batchForm.storage_requirements}
              onChange={(e) => setBatchForm({ ...batchForm, storage_requirements: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg w-full"
            />
            </div>
            <div className="flex gap-2">
              <Button type="submit">Save Batch</Button>
              <Button type="button" variant="outline" onClick={() => setShowAddBatch(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {expiryQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(expiryQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {overview && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            title="Expired Batches"
            value={overview.counts.Expired || 0}
            subtitle={`${(overview.units.Expired || 0).toLocaleString()} units blocked from transfer`}
            icon={<OctagonAlert className="w-5 h-5" />}
            accent="red"
          />
          <StatCard
            title="Critical Expiry (<=15d)"
            value={overview.counts.Critical || 0}
            subtitle={`${(overview.units.Critical || 0).toLocaleString()} units urgent`}
            icon={<Flame className="w-5 h-5" />}
            accent="red"
          />
          <StatCard
            title="Approaching (16-45d)"
            value={overview.counts['Approaching Expiry'] || 0}
            subtitle={`${(overview.units['Approaching Expiry'] || 0).toLocaleString()} units`}
            icon={<Hourglass className="w-5 h-5" />}
            accent="amber"
          />
          <StatCard
            title="Safe Batches (>45d)"
            value={overview.counts.Safe || 0}
            subtitle={`${(overview.units.Safe || 0).toLocaleString()} units`}
            icon={<ShieldCheck className="w-5 h-5" />}
            accent="green"
          />
        </div>
      )}

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
          <input aria-label="Search batches"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search batch number, medicine, or facility..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg"
          />
        </div>
        <select
          aria-label="Filter by expiry category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
        >
          <option value="">All At-Risk Categories</option>
          <option value="Expired">Expired</option>
          <option value="Critical">Critical (&le;15d)</option>
          <option value="Approaching Expiry">Approaching Expiry (16-45d)</option>
        </select>
      </Card>

      {items.length === 0 ? (
        <EmptyState
          title="No at-risk batches match your filter"
          description="All matching batches are within safe expiry thresholds."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
                <tr>
                  <th scope="col" className="py-3 px-4">Batch &amp; Storage</th>
                  <th scope="col" className="py-3 px-4">Facility &amp; Medicine</th>
                  <th scope="col" className="py-3 px-4">Qty</th>
                  <th scope="col" className="py-3 px-4">Expiry &amp; Days Left</th>
                  <th scope="col" className="py-3 px-4">FEFO Consumed / At Risk</th>
                  <th scope="col" className="py-3 px-4">Category</th>
                  <th scope="col" className="py-3 px-4">Recommended Action</th>
                  <th scope="col" className="py-3 px-4 text-right">Batch</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {items.map((b) => (
                  <tr key={b.batch_id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <code className="text-xs font-semibold text-brand-800 bg-slate-100 px-1.5 py-0.5 rounded">
                        {b.batch_number}
                      </code>
                      <p className="text-[11px] text-slate-600 mt-1">{b.storage_requirements}</p>
                    </td>
                    <td className="py-3 px-4">
                      <p className="font-semibold text-slate-900">{b.medicine_name}</p>
                      <p className="text-xs text-slate-600">{b.facility_name}</p>
                    </td>
                    <td className="py-3 px-4 font-semibold">{b.quantity}</td>
                    <td className="py-3 px-4 text-xs">
                      <p className="font-medium">{b.expiry_date}</p>
                      <p className={b.days_remaining <= 0 ? 'text-red-600 font-semibold' : 'text-slate-600'}>
                        {b.days_remaining <= 0 ? `Expired ${Math.abs(b.days_remaining)}d ago` : `${b.days_remaining} days left`}
                      </p>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <span className="text-emerald-700">{b.expected_consumed_before_expiry} consumed</span>
                      {' / '}
                      <span className="text-red-700 font-semibold">{b.quantity_at_risk} at risk</span>
                    </td>
                    <td className="py-3 px-4">
                      <Badge variant={riskVariant(b.expiry_category)}>{b.expiry_category}</Badge>
                    </td>
                    <td className="py-3 px-4 max-w-xs">
                      <Badge variant={actionVariant(b.recommended_action)}>
                        {ACTION_LABELS[b.recommended_action] || b.recommended_action}
                      </Badge>
                      <p className="mt-1 text-[11px] leading-snug text-slate-600">{b.action_rationale}</p>
                      {b.demand_source === 'default_fallback' && (
                        <p className="mt-1 text-[11px] text-amber-700">Demand estimate: default fallback (no prediction yet)</p>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setDeleteTarget(b)}
                        title="Dispose / remove batch"
                        aria-label={`Dispose / remove batch ${b.batch_number}`}
                        className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
                      >
                        <Trash2 className="w-3.5 h-3.5 text-red-600" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        title="Dispose Batch Record"
        message={`Are you sure you want to remove batch ${deleteTarget?.batch_number} (${deleteTarget?.quantity} units) from active inventory?`}
        confirmLabel="Remove Batch"
        danger
        busy={actionBusy}
        onConfirm={handleDeleteBatch}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
