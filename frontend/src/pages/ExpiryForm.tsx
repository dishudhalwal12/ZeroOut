import React from 'react';
import { Button, Card } from '../components/UI';

export interface InventoryOption {
  id: number;
  facility_name: string;
  medicine_name: string;
}

export interface BatchFormState {
  inventory_id: string;
  batch_number: string;
  quantity: number;
  expiry_date: string;
  storage_requirements: string;
}

interface ExpiryFormProps {
  inventories: InventoryOption[];
  batchForm: BatchFormState;
  onChange: (next: BatchFormState) => void;
  onSubmit: (e: React.FormEvent) => void;
  onCancel: () => void;
}

/** Add-batch form fields for the expiry page. */
export const ExpiryForm: React.FC<ExpiryFormProps> = ({ inventories, batchForm, onChange, onSubmit, onCancel }) => {
  const set = (patch: Partial<BatchFormState>) => onChange({ ...batchForm, ...patch });
  return (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-[#F8F8FA] mb-3">Register Medicine Batch</h2>
          <form onSubmit={onSubmit} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label htmlFor="batch-inventory" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Facility &amp; Medicine</label>
            <select
              id="batch-inventory"
              required
              aria-label="Select Facility and Medicine" aria-invalid={false}
              value={batchForm.inventory_id}
              onChange={(e) => set({ inventory_id: e.target.value })}
              className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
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
              <label htmlFor="batch-number" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Batch Number</label>
            <input
              id="batch-number"
              required
              aria-label="Batch Number" aria-invalid={false}
              placeholder="Batch Number (e.g. BATCH-2026-01)"
              value={batchForm.batch_number}
              onChange={(e) => set({ batch_number: e.target.value })}
              className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg w-full"
            />
            </div>
            <div>
              <label htmlFor="batch-quantity" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Batch Quantity</label>
            <input
              id="batch-quantity"
              type="number"
              min={1}
              required
              aria-label="Batch Quantity" aria-invalid={false}
              placeholder="Quantity"
              value={batchForm.quantity}
              onChange={(e) => set({ quantity: Number(e.target.value) })}
              className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg w-full"
            />
            </div>
            <div>
              <label htmlFor="batch-expiry-date" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Batch Expiry Date</label>
            <input
              id="batch-expiry-date"
              type="date"
              required
              aria-label="Batch Expiry Date" aria-invalid={false}
              value={batchForm.expiry_date}
              onChange={(e) => set({ expiry_date: e.target.value })}
              className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg w-full"
            />
            </div>
            <div>
              <label htmlFor="batch-storage" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Storage Requirements</label>
            <input
              id="batch-storage"
              required
              aria-label="Storage Requirements" aria-invalid={false}
              placeholder="Storage Requirements"
              value={batchForm.storage_requirements}
              onChange={(e) => set({ storage_requirements: e.target.value })}
              className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg w-full"
            />
            </div>
            <div className="flex gap-2">
              <Button type="submit">Save Batch</Button>
              <Button type="button" variant="outline" onClick={onCancel}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
  );
};
