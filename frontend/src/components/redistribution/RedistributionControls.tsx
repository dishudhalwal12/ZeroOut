import React from 'react';
import { Card } from '../UI';

interface RedistributionControlsProps {
  planningDays: number;
  onPlanningDaysChange: (value: number) => void;
  weightUnmet: number;
  onWeightUnmetChange: (value: number) => void;
  weightTransport: number;
  onWeightTransportChange: (value: number) => void;
}

/** Optimizer parameter inputs (planning horizon + objective weights). */
export const RedistributionControls: React.FC<RedistributionControlsProps> = ({
  planningDays,
  onPlanningDaysChange,
  weightUnmet,
  onWeightUnmetChange,
  weightTransport,
  onWeightTransportChange,
}) => (
  <Card className="p-4 grid grid-cols-1 sm:grid-cols-3 gap-4">
    <div>
      <label htmlFor="redist-planning-days" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
        Planning Horizon (Days)
      </label>
      <input id="redist-planning-days" aria-label="Planning horizon in days"
        type="number"
        min={7}
        max={90}
        value={planningDays}
        onChange={(e) => onPlanningDaysChange(Number(e.target.value))}
        className="w-full px-3 py-1.5 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
      />
    </div>
    <div>
      <label htmlFor="redist-unmet-weight" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
        Unmet Demand Penalty Weight
      </label>
      <input id="redist-unmet-weight" aria-label="Unmet demand penalty weight"
        type="number"
        min={1}
        max={50}
        value={weightUnmet}
        onChange={(e) => onWeightUnmetChange(Number(e.target.value))}
        className="w-full px-3 py-1.5 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
      />
    </div>
    <div>
      <label htmlFor="redist-transport-weight" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
        Transport Distance Weight
      </label>
      <input id="redist-transport-weight" aria-label="Transport distance weight"
        type="number"
        min={0}
        max={20}
        value={weightTransport}
        onChange={(e) => onWeightTransportChange(Number(e.target.value))}
        className="w-full px-3 py-1.5 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
      />
    </div>
  </Card>
);
