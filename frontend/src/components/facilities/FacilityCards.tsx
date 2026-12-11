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
              <Building2 className="w-4 h-4 text-[#C7B8EA] shrink-0" />
              <code className="text-xs font-bold text-[#C7B8EA] bg-[#2A2438] px-2 py-0.5 rounded tabular-nums">
                {f.facility_code}
              </code>
            </div>
            <Badge variant={f.is_active ? 'low' : 'neutral'}>
              {f.is_active ? 'Active' : 'Inactive'}
            </Badge>
          </div>
          <h3 className="mt-3 font-semibold text-[#F8F8FA]">{f.facility_name}</h3>
          <p className="text-xs text-[#B4B4BE] mt-1">{f.facility_type}</p>
          <p className="text-xs text-[#B4B4BE] mt-2">{f.address}</p>
        </div>

        <div className="mt-4 pt-3 border-t border-white/10 flex items-center justify-between text-xs text-[#B4B4BE]">
          <span>
            Capacity: <strong>{f.minimum_storage_capacity.toLocaleString()}</strong>
          </span>
          <span>
            {f.latitude.toFixed(2)}, {f.longitude.toFixed(2)}
          </span>
          {canDelete && (
            <button
              onClick={() => onDeleteRequest(f)}
              className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded text-[#FF8A80] hover:text-[#FF8A80] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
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
