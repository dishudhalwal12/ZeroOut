import React from 'react';
import { MapPin } from 'lucide-react';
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
import { AccessibleChart, Card } from '../UI';
import type { Facility } from './FacilityCards';

interface FacilityGeoChartProps {
  facilities: Facility[];
}

/** Regional facility geospatial scatter (latitude/longitude, bubble = capacity). */
export const FacilityGeoChart: React.FC<FacilityGeoChartProps> = ({ facilities: filtered }) => (
      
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
);
