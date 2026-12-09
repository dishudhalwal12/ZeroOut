import React, { useCallback, useState } from 'react';
import { Plus, Search, Trash2 } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { useAuth } from '../contexts/AuthContext';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
  riskVariant,
} from '../components/UI';

interface Medicine {
  id: number;
  medicine_name: string;
  generic_name: string;
  medicine_code: string;
  category: string;
  unit: string;
  criticality: string;
  minimum_safety_stock: number;
  unit_price: number;
  storage_requirements: string;
}

export const MedicinesPage: React.FC = () => {
  const { user } = useAuth();
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Medicine | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState({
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
          <h1 className="text-2xl font-bold text-slate-900">Medicine Catalogue</h1>
          <p className="text-sm text-slate-600">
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
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-800 mb-4">Add Medicine to Catalogue</h2>
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <input
              required
              aria-label="Medicine Name"
              placeholder="Medicine Name"
              value={form.medicine_name}
              onChange={(e) => setForm({ ...form, medicine_name: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Generic Name"
              placeholder="Generic Name"
              value={form.generic_name}
              onChange={(e) => setForm({ ...form, generic_name: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Medicine Code"
              placeholder="Code (e.g. MED-099)"
              value={form.medicine_code}
              onChange={(e) => setForm({ ...form, medicine_code: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Category"
              placeholder="Category"
              value={form.category}
              onChange={(e) => setForm({ ...form, category: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Unit"
              placeholder="Unit (vial, strip, bottle)"
              value={form.unit}
              onChange={(e) => setForm({ ...form, unit: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <select
              aria-label="Criticality"
              value={form.criticality}
              onChange={(e) => setForm({ ...form, criticality: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
            >
              <option value="Critical">Critical</option>
              <option value="Essential">Essential</option>
              <option value="Standard">Standard</option>
            </select>
            <input
              type="number"
              min={0}
              required
              aria-label="Minimum Safety Stock"
              placeholder="Minimum Safety Stock"
              value={form.minimum_safety_stock}
              onChange={(e) => setForm({ ...form, minimum_safety_stock: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              type="number"
              min={0}
              step="0.5"
              required
              aria-label="Unit Price"
              placeholder="Unit Price (INR)"
              value={form.unit_price}
              onChange={(e) => setForm({ ...form, unit_price: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Storage Requirements"
              placeholder="Storage Requirements"
              value={form.storage_requirements}
              onChange={(e) => setForm({ ...form, storage_requirements: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <div className="sm:col-span-2 lg:col-span-3 flex gap-2">
              <Button type="submit">Save Medicine</Button>
              <Button type="button" variant="outline" onClick={() => setShowForm(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      <Card className="p-4">
        <div className="relative">
          <Search className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
          <input aria-label="Search medicines"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search medicines by name, code, or category..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg"
          />
        </div>
      </Card>

      {loading ? (
        <LoadingSpinner label="Loading medicine catalogue..." />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
                <tr>
                  <th scope="col" className="py-3 px-4">Code</th>
                  <th scope="col" className="py-3 px-4">Medicine &amp; Generic</th>
                  <th scope="col" className="py-3 px-4">Category</th>
                  <th scope="col" className="py-3 px-4">Criticality</th>
                  <th scope="col" className="py-3 px-4">Safety Stock</th>
                  <th scope="col" className="py-3 px-4">Unit Price</th>
                  <th scope="col" className="py-3 px-4">Storage</th>
                  {user?.role === 'System Administrator' && <th scope="col" className="py-3 px-4 text-right">Action</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {filtered.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4 font-mono text-xs font-semibold text-brand-800">
                      {m.medicine_code}
                    </td>
                    <td className="py-3 px-4">
                      <p className="font-semibold text-slate-900">{m.medicine_name}</p>
                      <p className="text-xs text-slate-600">{m.generic_name}</p>
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">{m.category}</td>
                    <td className="py-3 px-4">
                      <Badge variant={riskVariant(m.criticality === 'Critical' ? 'Critical' : 'Low')}>
                        {m.criticality}
                      </Badge>
                    </td>
                    <td className="py-3 px-4 font-mono text-xs">
                      {m.minimum_safety_stock} {m.unit}
                    </td>
                    <td className="py-3 px-4 font-mono text-xs">₹{m.unit_price}</td>
                    <td className="py-3 px-4 text-xs text-slate-600">{m.storage_requirements}</td>
                    {user?.role === 'System Administrator' && (
                      <td className="py-3 px-4 text-right">
                        <button
                          onClick={() => setDeleteTarget(m)}
                          className="rounded text-red-600 hover:text-red-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
                          title="Delete medicine"
                          aria-label={`Delete medicine ${m.medicine_name}`}
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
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
