import React, { useCallback, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { useAuth } from '../contexts/AuthContext';
import {
  Button,
  Card,
  ConfirmDialog,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from '../components/UI';
import { MedicineFormCard } from '../components/medicines/MedicineFormCard';
import type { MedicineFormData } from '../components/medicines/MedicineFormCard';
import { MedicineTable } from '../components/medicines/MedicineTable';
import type { Medicine } from '../components/medicines/MedicineTable';

/** Medicine catalogue: search, create, and delete essential medicines. */
export const MedicinesPage: React.FC = () => {
  const { user } = useAuth();
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Medicine | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState<MedicineFormData>({
    medicine_name: '',
    generic_name: '',
    medicine_code: '',
    category: 'Antibiotics',
    unit: 'vial',
    criticality: 'Critical',
    minimum_safety_stock: 30,
    unit_price: 50,
    storage_requirements: 'Room Temperature (15-25C)',
  });

  const canEdit =
    user?.role === 'System Administrator' ||
    user?.role === 'Network Administrator' ||
    user?.role === 'Procurement Officer';

  const listQuery = useQueryResource<Medicine[]>(
    ['medicines'],
    async (signal) => (await api.get('/api/medicines', { signal })).data,
  );
  const medicines = listQuery.data ?? [];
  const loading = listQuery.isLoading;

  const loadMedicines = useCallback(async () => {
    invalidateQueryCache('medicines');
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/medicines', form);
      setSuccess(`Added ${form.medicine_name} to catalogue.`);
      setShowForm(false);
      loadMedicines();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setActionBusy(true);
    try {
      await api.delete(`/api/medicines/${deleteTarget.id}`);
      setSuccess(`Deleted ${deleteTarget.medicine_name}.`);
      setDeleteTarget(null);
      loadMedicines();
    } catch (err) {
      setError(getErrorMessage(err));
      setDeleteTarget(null);
    } finally {
      setActionBusy(false);
    }
  };

  const filtered = medicines.filter(
    (m) =>
      m.medicine_name.toLowerCase().includes(search.toLowerCase()) ||
      m.medicine_code.toLowerCase().includes(search.toLowerCase()) ||
      m.category.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Medicine Catalogue</h1>
          <p className="text-sm text-[#B4B4BE]">
            Essential medicines, criticality tiers, safety stock thresholds, and cold-chain constraints
          </p>
        </div>
        {canEdit && (
          <Button onClick={() => setShowForm((v) => !v)}>
            <Plus className="w-4 h-4" />
            Add Medicine
          </Button>
        )}
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {listQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(listQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {showForm && (
        <MedicineFormCard
          form={form}
          onFormChange={(patch) => setForm((prev) => ({ ...prev, ...patch }))}
          onSubmit={(e) => void handleCreate(e)}
          onCancel={() => setShowForm(false)}
        />
      )}

      <Card className="p-4">
        <div className="relative">
          <Search className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
          <input aria-label="Search medicines"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search medicines by name, code, or category..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
          />
        </div>
      </Card>

      {loading ? (
        <LoadingSpinner label="Loading medicine catalogue..." />
      ) : (
        <MedicineTable
          medicines={filtered}
          canDelete={user?.role === 'System Administrator'}
          onDeleteRequest={setDeleteTarget}
        />
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete Medicine"
        message={`Delete ${deleteTarget?.medicine_name} from the catalogue?`}
        confirmLabel="Delete"
        danger
        busy={actionBusy}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
