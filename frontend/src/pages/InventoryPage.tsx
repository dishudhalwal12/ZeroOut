import React, { useCallback, useState } from 'react';
import { Search } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { Badge, Button, Card, ErrorBanner, LoadingSpinner, SuccessBanner } from '../components/UI';

interface InventoryRow {
  id: number;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  medicine_code: string;
  unit: string;
  criticality: string;
  minimum_safety_stock: number;
  total_quantity: number;
  reserved_quantity: number;
  available_quantity: number;
}

/** Network inventory ledger with inline quantity editing. */
export const InventoryPage: React.FC = () => {
  const [search, setSearch] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTotal, setEditTotal] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);

  const listQuery = useQueryResource<InventoryRow[]>(
    ['inventory'],
    async (signal) => (await api.get('/api/inventory?limit=1000', { signal })).data,
  );
  const rows = listQuery.data ?? [];
  const loading = listQuery.isLoading;

  const loadInventory = useCallback(async () => {
    invalidateQueryCache('inventory');
  }, []);

  const handleSave = async (id: number) => {
    setError(null);
    setSuccess(null);
    try {
      await api.put(`/api/inventory/${id}`, { total_quantity: editTotal });
      setSuccess(`Updated inventory #${id} total quantity to ${editTotal}.`);
      setEditingId(null);
      loadInventory();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const filtered = rows.filter(
    (r) =>
      r.facility_name.toLowerCase().includes(search.toLowerCase()) ||
      r.medicine_name.toLowerCase().includes(search.toLowerCase()) ||
      r.medicine_code.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Network Inventory</h1>
        <p className="text-sm text-[#B4B4BE]">
          Real-time usable, reserved, and total stock across all monitored healthcare facilities
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {listQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(listQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      <Card className="p-4">
        <div className="relative">
          <Search className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
          <input aria-label="Search inventory"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by facility, medicine, or code..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
          />
        </div>
      </Card>

      {loading ? (
        <LoadingSpinner label="Loading inventory..." />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
            <caption className="sr-only">Network inventory by facility and medicine</caption>
              <thead className="bg-[#23232A] border-b border-white/10 text-xs font-semibold text-[#B4B4BE] uppercase">
                <tr>
                  <th scope="col" className="py-3 px-4">Facility</th>
                  <th scope="col" className="py-3 px-4">Medicine</th>
                  <th scope="col" className="py-3 px-4">Total</th>
                  <th scope="col" className="py-3 px-4">Reserved</th>
                  <th scope="col" className="py-3 px-4">Usable</th>
                  <th scope="col" className="py-3 px-4">Safety Stock</th>
                  <th scope="col" className="py-3 px-4">Status</th>
                  <th scope="col" className="py-3 px-4 text-right">Adjust</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/10 text-sm">
                {filtered.slice(0, 100).map((r) => {
                  const low = r.available_quantity <= r.minimum_safety_stock;
                  return (
                    <tr key={r.id} className="hover:bg-[#23232A]">
                      <td className="py-3 px-4 text-xs font-medium text-[#F8F8FA]">
                        {r.facility_name}
                      </td>
                      <td className="py-3 px-4">
                        <p className="font-semibold text-[#F8F8FA]">{r.medicine_name}</p>
                        <p className="text-xs text-[#B4B4BE]">{r.medicine_code}</p>
                      </td>
                      <td className="py-3 px-4 font-mono text-xs">
                        {editingId === r.id ? (
                          <input aria-label="Edit total quantity" aria-invalid={false}
                            type="number"
                            min={0}
                            value={editTotal}
                            onChange={(e) => setEditTotal(Number(e.target.value))}
                            className="w-20 px-2 py-1 min-h-[32px] border border-[#8E8E9A] rounded"
                          />
                        ) : (
                          r.total_quantity
                        )}
                      </td>
                      <td className="py-3 px-4 font-mono text-xs text-[#B4B4BE]">
                        {r.reserved_quantity}
                      </td>
                      <td className="py-3 px-4 font-bold text-[#F8F8FA]">
                        {r.available_quantity} {r.unit}
                      </td>
                      <td className="py-3 px-4 font-mono text-xs">{r.minimum_safety_stock}</td>
                      <td className="py-3 px-4">
                        <Badge variant={low ? 'critical' : 'low'}>
                          {low ? 'Below Safety' : 'Healthy'}
                        </Badge>
                      </td>
                      <td className="py-3 px-4 text-right">
                        {editingId === r.id ? (
                          <div className="flex justify-end gap-1">
                            <Button size="sm" onClick={() => handleSave(r.id)}>
                              Save
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => setEditingId(null)}
                            >
                              Cancel
                            </Button>
                          </div>
                        ) : (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              setEditingId(r.id);
                              setEditTotal(r.total_quantity);
                            }}
                          >
                            Edit
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
};
