import React, { useEffect, useRef, useState } from 'react';
import { api, getErrorMessage } from '../services/api';
import { useQueryResource } from '../hooks/useQueryResource';
import { ErrorBanner } from '../components/UI';
import { SimulationControls } from '../components/simulation/SimulationControls';
import { SimulationResultsPanel } from '../components/simulation/SimulationResultsPanel';
import type { SimResponse } from '../components/simulation/SimulationResultsPanel';

/** Interactive what-if simulation: demand/stock/lead-time/expiry scenario deltas. */
export const SimulationPage: React.FC = () => {
  const optionsQuery = useQueryResource(
    ['simulation-options'],
    async (signal) => {
      const [f, m] = await Promise.all([
        api.get('/api/facilities', { signal }),
        api.get('/api/medicines', { signal }),
      ]);
      return {
        facilities: f.data as { id: number; facility_name: string }[],
        medicines: m.data as { id: number; medicine_name: string }[],
      };
    },
  );
  const facilities = optionsQuery.data?.facilities ?? [];
  const medicines = optionsQuery.data?.medicines ?? [];

  const [facilityId, setFacilityId] = useState<number>(1);
  const [medicineId, setMedicineId] = useState<number>(1);
  const [demandMultiplier, setDemandMultiplier] = useState<number>(30);
  const [inventoryOverride, setInventoryOverride] = useState<string>('');
  const [leadTimeOverride, setLeadTimeOverride] = useState<string>('');
  const [safetyOverride, setSafetyOverride] = useState<string>('');
  const [expiryShift, setExpiryShift] = useState<number>(0);

  const [result, setResult] = useState<SimResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const seededDefaultsRef = useRef(false);
  useEffect(() => {
    // Seed default selections once, from the first loaded options snapshot;
    // the ref guard makes later selection changes no-ops (full deps listed).
    if (seededDefaultsRef.current) return;
    if (facilities.length && medicines.length) {
      seededDefaultsRef.current = true;
      if (facilityId === 1 && facilities[0].id !== 1) {
        setFacilityId(facilities[0].id);
      }
      if (medicineId === 1 && medicines[0].id !== 1) {
        setMedicineId(medicines[0].id);
      }
    }
  }, [facilities, medicines, facilityId, medicineId]);

  const runSimulation = async () => {
    setLoading(true);
    setError(null);
    try {
      const payload: Record<string, unknown> = {
        facility_id: facilityId,
        medicine_id: medicineId,
        demand_multiplier_pct: demandMultiplier,
        expiry_days_shift: expiryShift,
      };
      if (inventoryOverride !== '') payload.current_inventory_override = Number(inventoryOverride);
      if (leadTimeOverride !== '') payload.lead_time_days_override = Number(leadTimeOverride);
      if (safetyOverride !== '') payload.safety_stock_override = Number(safetyOverride);

      const res = await api.post('/api/simulation/run', payload);
      setResult(res.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const resetDefaults = () => {
    setDemandMultiplier(0);
    setInventoryOverride('');
    setLeadTimeOverride('');
    setSafetyOverride('');
    setExpiryShift(0);
    setResult(null);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">Interactive What-If Simulation</h1>
        <p className="text-sm text-[#B4B4BE]">
          Model demand surges, supplier delays, or stock changes without modifying live database inventory
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <SimulationControls
        facilities={facilities}
        medicines={medicines}
        facilityId={facilityId}
        onFacilityChange={setFacilityId}
        medicineId={medicineId}
        onMedicineChange={setMedicineId}
        demandMultiplier={demandMultiplier}
        onDemandMultiplierChange={setDemandMultiplier}
        inventoryOverride={inventoryOverride}
        onInventoryOverrideChange={setInventoryOverride}
        leadTimeOverride={leadTimeOverride}
        onLeadTimeOverrideChange={setLeadTimeOverride}
        safetyOverride={safetyOverride}
        onSafetyOverrideChange={setSafetyOverride}
        expiryShift={expiryShift}
        onExpiryShiftChange={setExpiryShift}
        loading={loading}
        onRun={() => void runSimulation()}
        onReset={resetDefaults}
      />

      <SimulationResultsPanel result={result} />
    </div>
  );
};
