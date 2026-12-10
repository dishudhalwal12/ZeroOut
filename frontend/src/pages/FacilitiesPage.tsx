import React, { useCallback, useState } from 'react';
import { Building2, MapPin, Plus, Search, Trash2 } from 'lucide-react';
import {
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { useAuth } from '../contexts/AuthContext';
import {
  AccessibleChart,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from '../components/UI';

interface Facility {
  id: number;
  facility_name: string;
  facility_code: string;
  facility_type: string;
  address: string;
  latitude: number;
  longitude: number;
  minimum_storage_capacity: number;
  is_active: boolean;
}

export const FacilitiesPage: React.FC = () => {
  const { user } = useAuth();
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Facility | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState({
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
          <h1 className="text-2xl font-bold text-slate-900">Healthcare Facilities Network</h1>
          <p className="text-sm text-slate-600">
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
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-800 mb-4">Register New Facility</h2>
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <input
              required
              aria-label="Facility Name"
              placeholder="Facility Name"
              value={form.facility_name}
              onChange={(e) => setForm({ ...form, facility_name: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Facility Code"
              placeholder="Code (e.g. FAC-M)"
              value={form.facility_code}
              onChange={(e) => setForm({ ...form, facility_code: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Facility Type"
              placeholder="Type (e.g. District Hospital)"
              value={form.facility_type}
              onChange={(e) => setForm({ ...form, facility_type: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              aria-label="Facility Address"
              placeholder="Address"
              value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg sm:col-span-2"
            />
            <input
              type="number"
              step="0.0001"
              required
              aria-label="Latitude"
              placeholder="Latitude"
              value={form.latitude}
              onChange={(e) => setForm({ ...form, latitude: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              type="number"
              step="0.0001"
              required
              aria-label="Longitude"
              placeholder="Longitude"
              value={form.longitude}
              onChange={(e) => setForm({ ...form, longitude: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              type="number"
              required
              aria-label="Minimum Storage Capacity"
              placeholder="Storage Capacity"
              value={form.minimum_storage_capacity}
              onChange={(e) => setForm({ ...form, minimum_storage_capacity: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <div className="sm:col-span-2 lg:col-span-3 flex gap-2">
              <Button type="submit">Save Facility</Button>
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
          <input aria-label="Search facilities"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search facilities by name, code, or city..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg"
          />
        </div>
      </Card>

      {!loading && filtered.length > 0 && (
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-3">
            <MapPin className="w-4 h-4 text-brand-700" />
            <h2 className="text-sm font-semibold text-slate-800">
              Regional Facility Geospatial Distribution (Lat / Lon Coordinates)
            </h2>
          </div>
          <AccessibleChart
                label={'Regional facility distribution by latitude and longitude'}
                heightClass="h-56"
                summary={filtered.map((f) => ({ label: f.facility_name, value: `${f.latitude}, ${f.longitude}` }))}
              >
                <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="#e4e4e7" />
                <XAxis type="number" dataKey="longitude" name="Longitude" domain={['auto', 'auto']} tick={{ fontSize: 11 }} />
                <YAxis type="number" dataKey="latitude" name="Latitude" domain={['auto', 'auto']} tick={{ fontSize: 11 }} />
                <ZAxis type="number" dataKey="minimum_storage_capacity" range={[80, 320]} name="Storage Capacity" />
                <Tooltip
                  contentStyle={{ borderRadius: '12px', border: '1px solid #e4e4e7', boxShadow: '0 8px 24px -8px rgba(9,9,11,0.12)' }}
                  cursor={{ strokeDasharray: '3 3' }}
                  formatter={(value: number | string, name: string) => [value, name]}
                  labelFormatter={(_, payload) => payload?.[0]?.payload?.facility_name || ''}
                />
                <Scatter name="Facilities" data={filtered} fill="#18181b" />
              </ScatterChart>
            </ResponsiveContainer>
              </AccessibleChart>
        </Card>
      )}

      {loading ? (
        <LoadingSpinner label="Loading facilities..." />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((f) => (
            <Card key={f.id} className="p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Building2 className="w-4 h-4 text-brand-700 shrink-0" />
                    <code className="text-xs font-bold text-brand-800 bg-brand-50 px-2 py-0.5 rounded tabular-nums">
                      {f.facility_code}
                    </code>
                  </div>
                  <Badge variant={f.is_active ? 'low' : 'neutral'}>
                    {f.is_active ? 'Active' : 'Inactive'}
                  </Badge>
                </div>
                <h3 className="mt-3 font-semibold text-slate-900">{f.facility_name}</h3>
                <p className="text-xs text-slate-600 mt-1">{f.facility_type}</p>
                <p className="text-xs text-slate-600 mt-2">{f.address}</p>
              </div>

              <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600">
                <span>
                  Capacity: <strong>{f.minimum_storage_capacity.toLocaleString()}</strong>
                </span>
                <span>
                  {f.latitude.toFixed(2)}, {f.longitude.toFixed(2)}
                </span>
                {user?.role === 'System Administrator' && (
                  <button
                    onClick={() => setDeleteTarget(f)}
                    className="rounded text-red-600 hover:text-red-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
                    title="Delete facility"
                    aria-label={`Delete facility ${f.facility_name}`}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
              </div>
            </Card>
          ))}
        </div>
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
