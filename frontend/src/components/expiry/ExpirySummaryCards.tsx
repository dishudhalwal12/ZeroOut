import React from 'react';
import { Flame, Hourglass, OctagonAlert, ShieldCheck } from 'lucide-react';
import { StatCard } from '../UI';

interface ExpirySummaryCardsProps {
  counts: Record<string, number>;
  units: Record<string, number>;
}

/** FEFO overview bucket cards: expired / critical / approaching / safe. */
export const ExpirySummaryCards: React.FC<ExpirySummaryCardsProps> = ({ counts, units }) => (
  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
    <StatCard
      title="Expired Batches"
      value={counts.Expired || 0}
      subtitle={`${(units.Expired || 0).toLocaleString()} units blocked from transfer`}
      icon={<OctagonAlert className="w-5 h-5" />}
      accent="red"
    />
    <StatCard
      title="Critical Expiry (<=15d)"
      value={counts.Critical || 0}
      subtitle={`${(units.Critical || 0).toLocaleString()} units urgent`}
      icon={<Flame className="w-5 h-5" />}
      accent="red"
    />
    <StatCard
      title="Approaching (16-45d)"
      value={counts['Approaching Expiry'] || 0}
      subtitle={`${(units['Approaching Expiry'] || 0).toLocaleString()} units`}
      icon={<Hourglass className="w-5 h-5" />}
      accent="amber"
    />
    <StatCard
      title="Safe Batches (>45d)"
      value={counts.Safe || 0}
      subtitle={`${(units.Safe || 0).toLocaleString()} units`}
      icon={<ShieldCheck className="w-5 h-5" />}
      accent="green"
    />
  </div>
);
