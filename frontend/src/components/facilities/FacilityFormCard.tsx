import React from 'react';
import { Button, Card } from '../UI';

export interface FacilityFormData {
  facility_name: string;
  facility_code: string;
  facility_type: string;
  address: string;
  latitude: number;
  longitude: number;
  minimum_storage_capacity: number;
}

interface FacilityFormCardProps {
  form: FacilityFormData;
  onFormChange: (patch: Partial<FacilityFormData>) => void;
  onSubmit: (e: React.FormEvent) => void;
  onCancel: () => void;
}

/** Inline create-facility form card (all inputs labelled for assistive tech). */
export const FacilityFormCard: React.FC<FacilityFormCardProps> = ({ form, onFormChange, onSubmit, onCancel }) => (
  <Card className="p-5">
    <h2 className="text-sm font-semibold text-[#F8F8FA] mb-4">Register New Facility</h2>
    <form onSubmit={onSubmit} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      <input
        required
        aria-label="Facility Name" aria-invalid={false}
        placeholder="Facility Name"
        value={form.facility_name}
        onChange={(e) => onFormChange({ facility_name: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Facility Code" aria-invalid={false}
        placeholder="Code (e.g. FAC-M)"
        value={form.facility_code}
        onChange={(e) => onFormChange({ facility_code: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Facility Type" aria-invalid={false}
        placeholder="Type (e.g. District Hospital)"
        value={form.facility_type}
        onChange={(e) => onFormChange({ facility_type: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        required
        aria-label="Facility Address" aria-invalid={false}
        placeholder="Address"
        value={form.address}
        onChange={(e) => onFormChange({ address: e.target.value })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg sm:col-span-2"
      />
      <input
        type="number"
        step="0.0001"
        required
        aria-label="Latitude" aria-invalid={false}
        placeholder="Latitude"
        value={form.latitude}
        onChange={(e) => onFormChange({ latitude: Number(e.target.value) })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        type="number"
        step="0.0001"
        required
        aria-label="Longitude" aria-invalid={false}
        placeholder="Longitude"
        value={form.longitude}
        onChange={(e) => onFormChange({ longitude: Number(e.target.value) })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <input
        type="number"
        required
        aria-label="Minimum Storage Capacity" aria-invalid={false}
        placeholder="Storage Capacity"
        value={form.minimum_storage_capacity}
        onChange={(e) => onFormChange({ minimum_storage_capacity: Number(e.target.value) })}
        className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
      />
      <div className="sm:col-span-2 lg:col-span-3 flex gap-2">
        <Button type="submit">Save Facility</Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  </Card>
);
