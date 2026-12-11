import React from 'react';
import { AlertTriangle, ShoppingCart } from 'lucide-react';
import { Button, Card } from '../UI';

export interface CriticalShortage {
  id: number;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  days_of_stock: number | null;
}

interface UnmatchedCriticalPanelProps {
  unmatchedCritical: CriticalShortage[];
  onOpenProcurement: () => void;
}

/** Critical shortages with no safe donor — procurement is the safe action. */
export const UnmatchedCriticalPanel: React.FC<UnmatchedCriticalPanelProps> = ({
  unmatchedCritical,
  onOpenProcurement,
}) => (
  <Card className="p-5 space-y-3">
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
      <div className="flex items-center gap-2">
        <AlertTriangle className="w-4 h-4 text-[#FF8A80]" />
        <h2 className="text-sm font-semibold text-[#F8F8FA]">
          Critical Shortages Without Safe Network Donor ({unmatchedCritical.length}) — Procurement Recommended
        </h2>
      </div>
      <Button size="sm" variant="outline" onClick={onOpenProcurement}>
        <ShoppingCart className="w-3.5 h-3.5" />
        Open Procurement Planning
      </Button>
    </div>
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
      {unmatchedCritical.slice(0, 6).map((c) => (
        <div key={c.id} className="rounded-r-xl rounded-l-sm border border-white/10 border-l-4 border-l-[#F04438] bg-[#1B1B1F] p-2.5 shadow-sm">
          <p className="font-semibold text-[#F8F8FA]">{c.medicine_name}</p>
          <p className="text-[#B4B4BE]">{c.facility_name}</p>
          <p className="mt-0.5 inline-block rounded-full bg-[#331B18] px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#FF8A80]">{c.days_of_stock ?? '∞'} days of stock left</p>
        </div>
      ))}
    </div>
  </Card>
);
