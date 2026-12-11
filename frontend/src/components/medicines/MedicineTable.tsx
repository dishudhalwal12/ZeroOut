import React from 'react';
import { Trash2 } from 'lucide-react';
import { Badge, Card, riskVariant } from '../UI';

export interface Medicine {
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

interface MedicineTableProps {
  medicines: Medicine[];
  canDelete: boolean;
  onDeleteRequest: (medicine: Medicine) => void;
}

/** Medicine catalogue table (delete affordance for System Administrators only). */
export const MedicineTable: React.FC<MedicineTableProps> = ({ medicines, canDelete, onDeleteRequest }) => (
  <Card className="overflow-hidden">
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <caption className="sr-only">Medicine catalogue</caption>
        <thead className="bg-[#23232A] border-b border-white/10 text-xs font-semibold text-[#B4B4BE] uppercase">
          <tr>
            <th scope="col" className="py-3 px-4">Code</th>
            <th scope="col" className="py-3 px-4">Medicine &amp; Generic</th>
            <th scope="col" className="py-3 px-4">Category</th>
            <th scope="col" className="py-3 px-4">Criticality</th>
            <th scope="col" className="py-3 px-4">Safety Stock</th>
            <th scope="col" className="py-3 px-4">Unit Price</th>
            <th scope="col" className="py-3 px-4">Storage</th>
            {canDelete && <th scope="col" className="py-3 px-4 text-right">Action</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/10 text-sm">
          {medicines.map((m) => (
            <tr key={m.id} className="hover:bg-[#23232A]">
              <td className="py-3 px-4 font-mono text-xs font-semibold text-[#C7B8EA]">
                {m.medicine_code}
              </td>
              <td className="py-3 px-4">
                <p className="font-semibold text-[#F8F8FA]">{m.medicine_name}</p>
                <p className="text-xs text-[#B4B4BE]">{m.generic_name}</p>
              </td>
              <td className="py-3 px-4 text-xs text-[#B4B4BE]">{m.category}</td>
              <td className="py-3 px-4">
                <Badge variant={riskVariant(m.criticality === 'Critical' ? 'Critical' : 'Low')}>
                  {m.criticality}
                </Badge>
              </td>
              <td className="py-3 px-4 font-mono text-xs">
                {m.minimum_safety_stock} {m.unit}
              </td>
              <td className="py-3 px-4 font-mono text-xs">₹{m.unit_price}</td>
              <td className="py-3 px-4 text-xs text-[#B4B4BE]">{m.storage_requirements}</td>
              {canDelete && (
                <td className="py-3 px-4 text-right">
                  <button
                    onClick={() => onDeleteRequest(m)}
                    className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded text-[#FF8A80] hover:text-[#FF8A80] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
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
);
