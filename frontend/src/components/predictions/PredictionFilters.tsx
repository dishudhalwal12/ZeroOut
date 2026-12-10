import React from 'react';
import { Search } from 'lucide-react';
import { Card } from '../UI';

interface PredictionFiltersProps {
  search: string;
  onSearchChange: (value: string) => void;
  riskFilter: string;
  onRiskFilterChange: (value: string) => void;
}

const RISK_CHIPS = [
  { value: '', label: 'All' },
  { value: 'Critical', label: 'Critical' },
  { value: 'High', label: 'High' },
  { value: 'Medium', label: 'Medium' },
  { value: 'Low', label: 'Low' },
];

/** Search box + risk-level select/chips for the predictions table. */
export const PredictionFilters: React.FC<PredictionFiltersProps> = ({
  search,
  onSearchChange,
  riskFilter,
  onRiskFilterChange,
}) => (
  <Card className="p-4 flex flex-col sm:flex-row sm:flex-wrap gap-3">
    <div className="relative flex-1">
      <Search className="w-4 h-4 text-slate-600 absolute left-3 top-2.5" />
      <input aria-label="Search predictions"
        type="text"
        value={search}
        onChange={(e) => onSearchChange(e.target.value)}
        placeholder="Search facility or medicine..."
        className="w-full pl-9 pr-3 py-2 text-sm border border-slate-500 rounded-lg focus:ring-2 focus:ring-brand-700 outline-none"
      />
    </div>
    <select
      aria-label="Filter by risk level"
      value={riskFilter}
      onChange={(e) => onRiskFilterChange(e.target.value)}
      className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
    >
      <option value="">All Risk Levels</option>
      <option value="Critical">Critical</option>
      <option value="High">High</option>
      <option value="Medium">Medium</option>
      <option value="Low">Low</option>
    </select>
    <div className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-slate-200 bg-slate-100 p-1" role="group" aria-label="Filter by risk">
      {RISK_CHIPS.map((chip) => {
        const active = riskFilter === chip.value;
        return (
          <button
            key={chip.label}
            type="button"
            aria-pressed={active}
            onClick={() => onRiskFilterChange(chip.value)}
            className={`min-h-[32px] rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2 ${
              active
                ? 'bg-brand-800 text-white shadow-sm'
                : 'text-slate-700 hover:bg-white/70'
            }`}
          >
            {chip.label}
          </button>
        );
      })}
    </div>
  </Card>
);
