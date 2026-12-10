import React, { useEffect, useRef, useState } from 'react';
import { Play, RotateCcw, Sliders } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { useQueryResource } from '../hooks/useQueryResource';
import { Badge, Button, Card, ErrorBanner, riskVariant } from '../components/UI';

interface SimMetrics {
  usable_stock: number;
  daily_demand: number;
  days_of_stock: number | null;
  demand_source?: string;
  predicted_stockout_date: string | null;
  risk_level: string;
  reorder_point: number;
  recommended_procurement_qty: number;
  redistribution_possible: boolean;
  suggested_transfer_qty: number;
  suggested_donor_facility: string | null;
  expiring_within_30d_qty: number;
}

interface SimResponse {
  facility_name: string;
  medicine_name: string;
  original: SimMetrics;
  simulated: SimMetrics;
  delta_days_of_stock: number | null;
  delta_procurement_qty: number;
  summary: string;
}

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
        <h1 className="text-2xl font-bold text-slate-900">Interactive What-If Simulation</h1>
        <p className="text-sm text-slate-600">
          Model demand surges, supplier delays, or stock changes without modifying live database inventory
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <Card className="p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          <div>
            <label htmlFor="sim-facility" className="block text-xs font-semibold text-slate-700 mb-1">Facility</label>
            <select id="sim-facility" aria-label="Select facility for simulation"
              value={facilityId}
              onChange={(e) => setFacilityId(Number(e.target.value))}
              className="w-full px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
            >
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.facility_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="sim-medicine" className="block text-xs font-semibold text-slate-700 mb-1">Medicine</label>
            <select id="sim-medicine" aria-label="Select medicine for simulation"
              value={medicineId}
              onChange={(e) => setMedicineId(Number(e.target.value))}
              className="w-full px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
            >
              {medicines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.medicine_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Demand Change: <strong>{demandMultiplier > 0 ? `+${demandMultiplier}%` : `${demandMultiplier}%`}</strong>
            </label>
            <input id="sim-inventory-override" aria-label="Current inventory override"
              type="range"
              min={-50}
              max={200}
              step={5}
              value={demandMultiplier}
              onChange={(e) => setDemandMultiplier(Number(e.target.value))}
              className="w-full accent-brand-800"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Override Current Inventory (optional)
            </label>
            <input id="sim-demand-override" aria-label="Daily demand override"
              type="number"
              min={0}
              value={inventoryOverride}
              onChange={(e) => setInventoryOverride(e.target.value)}
              placeholder="Use live DB stock"
              className="w-full px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Override Supplier Lead Time (days)
            </label>
            <input id="sim-demand-multiplier" aria-label="Demand surge multiplier percentage"
              type="number"
              min={1}
              max={180}
              value={leadTimeOverride}
              onChange={(e) => setLeadTimeOverride(e.target.value)}
              placeholder="Use avg supplier lead time"
              className="w-full px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Override Safety Stock (optional)
            </label>
            <input id="sim-lead-override" aria-label="Lead time override in days"
              type="number"
              min={0}
              value={safetyOverride}
              onChange={(e) => setSafetyOverride(e.target.value)}
              placeholder="Use medicine safety stock"
              className="w-full px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Shift Batch Expiry Dates (days)
            </label>
            <input id="sim-safety-override" aria-label="Safety stock override"
              type="number"
              min={-365}
              max={365}
              value={expiryShift}
              onChange={(e) => setExpiryShift(Number(e.target.value))}
              className="w-full px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2">
          <Button onClick={runSimulation} disabled={loading}>
            <Play className="w-4 h-4" />
            {loading ? 'Simulating...' : 'Run What-If Simulation'}
          </Button>
          <Button variant="outline" onClick={resetDefaults}>
            <RotateCcw className="w-4 h-4" />
            Reset Scenario
          </Button>
        </div>
      </Card>

      {!result && (
        <Card className="p-5">
          <p className="text-sm font-semibold text-slate-900">Ready to Simulate</p>
          <p className="mt-1 text-xs text-slate-600">Run a scenario to compare live operations against modeled changes across four levers:</p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {['Demand Surge', 'Stock Override', 'Supplier Delay', 'Expiry Shift'].map((lever) => (
              <span key={lever} className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">{lever}</span>
            ))}
          </div>
        </Card>
      )}

      {result && (
        <div className="space-y-4">
          <Card className="p-4 bg-brand-50 border-brand-200 flex items-center gap-3">
            <Sliders className="w-5 h-5 text-brand-800 shrink-0" />
            <p className="text-sm font-medium text-brand-900">{result.summary}</p>
          </Card>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {[
              { title: 'Baseline (Live DB)', data: result.original },
              { title: 'Simulated Scenario', data: result.simulated },
            ].map((col) => (
              <Card key={col.title} className={col.title.startsWith('Simulated') ? 'p-5 space-y-3 border-brand-800/60 shadow-md' : 'p-5 space-y-3'}>
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <h3 className="font-semibold text-slate-900">{col.title}</h3>
                  <Badge variant={riskVariant(col.data.risk_level)}>{col.data.risk_level} Risk</Badge>
                </div>
                <div className="grid grid-cols-2 gap-3 text-sm tabular-nums">
                  <div>
                    <span className="text-xs text-slate-600 block">Usable Stock</span>
                    <span className="font-bold text-slate-900">{col.data.usable_stock} units</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-600 block">Daily Demand</span>
                    <span className="font-bold text-slate-900">{col.data.daily_demand} /day</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-600 block">Days of Stock</span>
                    <span className="font-bold text-slate-900">{col.data.days_of_stock ?? '∞'} days</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-600 block">Predicted Stockout</span>
                    <span className="font-semibold text-slate-900">
                      {col.data.predicted_stockout_date || 'None (180d+)'}
                    </span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-600 block">Reorder Point (ROP)</span>
                    <span className="font-semibold text-slate-900">{col.data.reorder_point}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-600 block">30d Procurement Need</span>
                    <span className="font-bold text-brand-800">
                      {col.data.recommended_procurement_qty} units
                    </span>
                  </div>
                </div>
                <div className="pt-2 border-t border-slate-100 text-xs text-slate-600">
                  {col.data.redistribution_possible ? (
                    <span className="text-emerald-700 font-medium">
                      Redistribution available: +{col.data.suggested_transfer_qty} units from{' '}
                      {col.data.suggested_donor_facility}
                    </span>
                  ) : (
                    <span>No eligible donor surplus available; procurement recommended.</span>
                  )}
                </div>
              </Card>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
