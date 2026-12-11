import React, { useCallback, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { ExpiryForm, type BatchFormState, type InventoryOption } from './ExpiryForm';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import {
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from '../components/UI';
import { ExpiryBatchTable } from '../components/expiry/ExpiryBatchTable';
import type { AtRiskBatch } from '../components/expiry/ExpiryBatchTable';
import { ExpirySummaryCards } from '../components/expiry/ExpirySummaryCards';

/** Batch & expiry intelligence (FEFO): at-risk batches, actions, disposal. */
export const ExpiryPage: React.FC = () => {
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AtRiskBatch | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [showAddBatch, setShowAddBatch] = useState(false);
  const [batchForm, setBatchForm] = useState<BatchFormState>({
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
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Batch &amp; Expiry Intelligence (FEFO)</h1>
          <p className="text-sm text-[#B4B4BE]">
            First-Expiry-First-Out consumption projection, wastage risk detection, and cold-chain tracking
          </p>
        </div>
        <Button onClick={() => setShowAddBatch((v) => !v)}>
          <Plus className="w-4 h-4" />
          Add Batch
        </Button>
      </div>

      {showAddBatch && (
        <ExpiryForm inventories={inventories} batchForm={batchForm} onChange={setBatchForm} onSubmit={handleAddBatch} onCancel={() => setShowAddBatch(false)} />
      )}

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {expiryQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(expiryQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {overview && <ExpirySummaryCards counts={overview.counts} units={overview.units} />}

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
          <input aria-label="Search batches"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search batch number, medicine, or facility..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
          />
        </div>
        <select
          aria-label="Filter by expiry category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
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
        <ExpiryBatchTable items={items} onDeleteRequest={setDeleteTarget} />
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
