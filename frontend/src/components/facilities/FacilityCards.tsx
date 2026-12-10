import React from 'react';
import { Building2, Trash2 } from 'lucide-react';
import { Badge, Card } from '../UI';

export interface Facility {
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

interface FacilityCardsProps {
  facilities: Facility[];
  canDelete: boolean;
  onDeleteRequest: (facility: Facility) => void;
}

/** Facility card grid (delete affordance only for System Administrators). */
export const FacilityCards: React.FC<FacilityCardsProps> = ({ facilities, canDelete, onDeleteRequest }) => (
  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
    {facilities.map((f) => (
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
          {canDelete && (
            <button
              onClick={() => onDeleteRequest(f)}
              className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded text-red-600 hover:text-red-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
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
);
