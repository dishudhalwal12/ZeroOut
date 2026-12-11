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
import {
  CHART_GRID_STROKE,
  CHART_LAVENDER,
  CHART_TICK_FILL,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
  CHART_TOOLTIP_STYLE,
} from '../../constants/charts';
import type { Facility } from './FacilityCards';

interface FacilityGeoChartProps {
  facilities: Facility[];
}

/** Regional facility geospatial scatter (latitude/longitude, bubble = capacity). */
export const FacilityGeoChart: React.FC<FacilityGeoChartProps> = ({ facilities: filtered }) => (
      
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-3">
            <MapPin className="w-4 h-4 text-[#C7B8EA]" />
            <h2 className="text-sm font-semibold text-[#F8F8FA]">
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
                <CartesianGrid vertical={false} strokeDasharray="3 3" stroke={CHART_GRID_STROKE} />
                <XAxis type="number" dataKey="longitude" name="Longitude" domain={['auto', 'auto']} tick={{ fontSize: 11, fill: CHART_TICK_FILL }} />
                <YAxis type="number" dataKey="latitude" name="Latitude" domain={['auto', 'auto']} tick={{ fontSize: 11, fill: CHART_TICK_FILL }} />
                <ZAxis type="number" dataKey="minimum_storage_capacity" range={[80, 320]} name="Storage Capacity" />
                <Tooltip
                  contentStyle={CHART_TOOLTIP_STYLE}
                  itemStyle={CHART_TOOLTIP_ITEM_STYLE}
                  labelStyle={CHART_TOOLTIP_LABEL_STYLE}
                  cursor={{ strokeDasharray: '3 3' }}
                  formatter={(value: number | string, name: string) => [value, name]}
                  labelFormatter={(_, payload) => payload?.[0]?.payload?.facility_name || ''}
                />
                <Scatter name="Facilities" data={filtered} fill={CHART_LAVENDER} fillOpacity={0.85} />
              </ScatterChart>
            </ResponsiveContainer>
              </AccessibleChart>
        </Card>
);
