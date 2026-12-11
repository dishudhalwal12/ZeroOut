import React from 'react';
import { Button, Card } from '../UI';

export interface MedicineFormData {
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

interface MedicineFormCardProps {
  form: MedicineFormData;
  onFormChange: (patch: Partial<MedicineFormData>) => void;
  onSubmit: (e: React.FormEvent) => void;
  onCancel: () => void;
}

/** Inline add-medicine form card (all inputs labelled for assistive tech). */
export const MedicineFormCard: React.FC<MedicineFormCardProps> = ({ form, onFormChange, onSubmit, onCancel }) => (
  <Card className="p-5">
    <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">Add Medicine to Catalogue</h2>
    <form onSubmit={onSubmit} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      <input
        required
        aria-label="Medicine Name" aria-invalid={false}
        placeholder="Medicine Name"
        value={form.medicine_name}
        onChange={(e) => onFormChange({ medicine_name: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Generic Name" aria-invalid={false}
        placeholder="Generic Name"
        value={form.generic_name}
        onChange={(e) => onFormChange({ generic_name: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Medicine Code" aria-invalid={false}
        placeholder="Code (e.g. MED-099)"
        value={form.medicine_code}
        onChange={(e) => onFormChange({ medicine_code: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Category" aria-invalid={false}
        placeholder="Category"
        value={form.category}
        onChange={(e) => onFormChange({ category: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Unit" aria-invalid={false}
        placeholder="Unit (vial, strip, bottle)"
        value={form.unit}
        onChange={(e) => onFormChange({ unit: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <select
        aria-label="Criticality" aria-invalid={false}
        value={form.criticality}
        onChange={(e) => onFormChange({ criticality: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
      >
        <option value="Critical">Critical</option>
        <option value="Essential">Essential</option>
        <option value="Standard">Standard</option>
      </select>
      <input
        type="number"
        min={0}
        required
        aria-label="Minimum Safety Stock" aria-invalid={false}
        placeholder="Minimum Safety Stock"
        value={form.minimum_safety_stock}
        onChange={(e) => onFormChange({ minimum_safety_stock: Number(e.target.value) })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        type="number"
        min={0}
        step="0.5"
        required
        aria-label="Unit Price" aria-invalid={false}
        placeholder="Unit Price (INR)"
        value={form.unit_price}
        onChange={(e) => onFormChange({ unit_price: Number(e.target.value) })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Storage Requirements" aria-invalid={false}
        placeholder="Storage Requirements"
        value={form.storage_requirements}
        onChange={(e) => onFormChange({ storage_requirements: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <div className="sm:col-span-2 lg:col-span-3 flex gap-2">
        <Button type="submit">Save Medicine</Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  </Card>
);
