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
import { FacilityCards } from '../components/facilities/FacilityCards';
import { FacilityGeoChart } from '../components/facilities/FacilityGeoChart';
import type { Facility } from '../components/facilities/FacilityCards';
import { FacilityFormCard } from '../components/facilities/FacilityFormCard';
import type { FacilityFormData } from '../components/facilities/FacilityFormCard';

/** Healthcare facilities network: registry cards, geospatial chart, create/delete. */
export const FacilitiesPage: React.FC = () => {
  const { user } = useAuth();
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Facility | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState<FacilityFormData>({
    facility_name: '',
    facility_code: '',
    facility_type: 'Community Hospital',
    address: '',
    latitude: 12.97,
    longitude: 77.59,
    minimum_storage_capacity: 2000,
  });

  const canEdit =
    user?.role === 'System Administrator' || user?.role === 'Network Administrator';

  const listQuery = useQueryResource<Facility[]>(
    ['facilities'],
    async (signal) => (await api.get('/api/facilities', { signal })).data,
  );
  const facilities = listQuery.data ?? [];
  const loading = listQuery.isLoading;

  const loadFacilities = useCallback(async () => {
    invalidateQueryCache('facilities');
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/facilities', form);
      setSuccess(`Added facility ${form.facility_name}.`);
      setShowForm(false);
      setForm({
        facility_name: '',
        facility_code: '',
        facility_type: 'Community Hospital',
        address: '',
        latitude: 12.97,
        longitude: 77.59,
        minimum_storage_capacity: 2000,
      });
      loadFacilities();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setActionBusy(true);
    try {
      await api.delete(`/api/facilities/${deleteTarget.id}`);
      setSuccess(`Deleted facility ${deleteTarget.facility_name}.`);
      setDeleteTarget(null);
      loadFacilities();
    } catch (err) {
      setError(getErrorMessage(err));
      setDeleteTarget(null);
    } finally {
      setActionBusy(false);
    }
  };

  const filtered = facilities.filter(
    (f) =>
      f.facility_name.toLowerCase().includes(search.toLowerCase()) ||
      f.facility_code.toLowerCase().includes(search.toLowerCase()) ||
      f.address.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Healthcare Facilities Network</h1>
          <p className="text-sm text-[#B4B4BE]">
            Connected hospitals, regional depots, and primary health centers
          </p>
        </div>
        {canEdit && (
          <Button onClick={() => setShowForm((v) => !v)}>
            <Plus className="w-4 h-4" />
            Add Facility
          </Button>
        )}
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {listQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(listQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {showForm && (
        <FacilityFormCard
          form={form}
          onFormChange={(patch) => setForm((prev) => ({ ...prev, ...patch }))}
          onSubmit={(e) => void handleCreate(e)}
          onCancel={() => setShowForm(false)}
        />
      )}

      <Card className="p-4">
        <div className="relative">
          <Search className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
          <input aria-label="Search facilities"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search facilities by name, code, or city..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
          />
        </div>
      </Card>

      {!loading && filtered.length > 0 && <FacilityGeoChart facilities={filtered} />}

      {loading ? (
        <LoadingSpinner label="Loading facilities..." />
      ) : (
        <FacilityCards
          facilities={filtered}
          canDelete={user?.role === 'System Administrator'}
          onDeleteRequest={setDeleteTarget}
        />
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete Facility"
        message={`Delete ${deleteTarget?.facility_name}? This will remove associated inventory and predictions.`}
        confirmLabel="Delete"
        danger
        busy={actionBusy}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
