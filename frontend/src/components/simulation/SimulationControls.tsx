import React from 'react';
import { Play, RotateCcw } from 'lucide-react';
import { Button, Card } from '../UI';

interface SimulationControlsProps {
  facilities: { id: number; facility_name: string }[];
  medicines: { id: number; medicine_name: string }[];
  facilityId: number;
  onFacilityChange: (value: number) => void;
  medicineId: number;
  onMedicineChange: (value: number) => void;
  demandMultiplier: number;
  onDemandMultiplierChange: (value: number) => void;
  inventoryOverride: string;
  onInventoryOverrideChange: (value: string) => void;
  leadTimeOverride: string;
  onLeadTimeOverrideChange: (value: string) => void;
  safetyOverride: string;
  onSafetyOverrideChange: (value: string) => void;
  expiryShift: number;
  onExpiryShiftChange: (value: number) => void;
  loading: boolean;
  onRun: () => void;
  onReset: () => void;
}

/** What-if scenario input controls (facility/medicine/demand/stock/lead-time/safety/expiry). */
export const SimulationControls: React.FC<SimulationControlsProps> = (props) => (
  <Card className="p-5 space-y-4">
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
      <div>
        <label htmlFor="sim-facility" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Facility</label>
        <select id="sim-facility" aria-label="Select facility for simulation"
          value={props.facilityId}
          onChange={(e) => props.onFacilityChange(Number(e.target.value))}
          className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
        >
          {props.facilities.map((f) => (
            <option key={f.id} value={f.id}>
              {f.facility_name}
            </option>
          ))}
        </select>
      </div>

      <div>
        <label htmlFor="sim-medicine" className="block text-xs font-semibold text-[#E4E4EA] mb-1">Medicine</label>
        <select id="sim-medicine" aria-label="Select medicine for simulation"
          value={props.medicineId}
          onChange={(e) => props.onMedicineChange(Number(e.target.value))}
          className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F]"
        >
          {props.medicines.map((m) => (
            <option key={m.id} value={m.id}>
              {m.medicine_name}
            </option>
          ))}
        </select>
      </div>

      <div>
        <label className="block text-xs font-semibold text-[#E4E4EA] mb-1">
          Demand Change: <strong>{props.demandMultiplier > 0 ? `+${props.demandMultiplier}%` : `${props.demandMultiplier}%`}</strong>
        </label>
        <input id="sim-inventory-override" aria-label="Current inventory override"
          type="range"
          min={-50}
          max={200}
          step={5}
          value={props.demandMultiplier}
          onChange={(e) => props.onDemandMultiplierChange(Number(e.target.value))}
          className="w-full accent-[#C7B8EA]"
        />
      </div>

      <div>
        <label className="block text-xs font-semibold text-[#E4E4EA] mb-1">
          Override Current Inventory (optional)
        </label>
        <input id="sim-demand-override" aria-label="Daily demand override"
          type="number"
          min={0}
          value={props.inventoryOverride}
          onChange={(e) => props.onInventoryOverrideChange(e.target.value)}
          placeholder="Use live DB stock"
          className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
        />
      </div>

      <div>
        <label className="block text-xs font-semibold text-[#E4E4EA] mb-1">
          Override Supplier Lead Time (days)
        </label>
        <input id="sim-demand-multiplier" aria-label="Demand surge multiplier percentage"
          type="number"
          min={1}
          max={180}
          value={props.leadTimeOverride}
          onChange={(e) => props.onLeadTimeOverrideChange(e.target.value)}
          placeholder="Use avg supplier lead time"
          className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
        />
      </div>

      <div>
        <label className="block text-xs font-semibold text-[#E4E4EA] mb-1">
          Override Safety Stock (optional)
        </label>
        <input id="sim-lead-override" aria-label="Lead time override in days"
          type="number"
          min={0}
          value={props.safetyOverride}
          onChange={(e) => props.onSafetyOverrideChange(e.target.value)}
          placeholder="Use medicine safety stock"
          className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
        />
      </div>

      <div>
        <label className="block text-xs font-semibold text-[#E4E4EA] mb-1">
          Shift Batch Expiry Dates (days)
        </label>
        <input id="sim-safety-override" aria-label="Safety stock override"
          type="number"
          min={-365}
          max={365}
          value={props.expiryShift}
          onChange={(e) => props.onExpiryShiftChange(Number(e.target.value))}
          className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
        />
      </div>
    </div>

    <div className="flex flex-wrap items-center gap-3 pt-2">
      <Button onClick={props.onRun} disabled={props.loading}>
        <Play className="w-4 h-4" />
        {props.loading ? 'Simulating...' : 'Run What-If Simulation'}
      </Button>
      <Button variant="outline" onClick={props.onReset}>
        <RotateCcw className="w-4 h-4" />
        Reset Scenario
      </Button>
    </div>
  </Card>
);
