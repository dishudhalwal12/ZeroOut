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
      <Search className="w-4 h-4 text-[#B4B4BE] absolute left-3 top-2.5" />
      <input aria-label="Search predictions"
        type="text"
        value={search}
        onChange={(e) => onSearchChange(e.target.value)}
        placeholder="Search facility or medicine..."
        className="w-full pl-9 pr-3 py-2 text-sm border border-[#8E8E9A] rounded-lg focus:ring-2 focus:ring-[#C7B8EA] outline-none"
      />
    </div>
    {/* The pill bar below is the single visible risk-filter control. This
        select stays screen-reader-only (revealing on keyboard focus) because
        the a11y/test contract queries it by label; it is never duplicated
        visually alongside the pills. */}
    <select
      aria-label="Filter by risk level"
      value={riskFilter}
      onChange={(e) => onRiskFilterChange(e.target.value)}
      className="sr-only focus:not-sr-only focus:px-3 focus:py-2 focus:text-sm focus:bg-[#242429] focus:border focus:border-[#8E8E9A] focus:rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA]"
    >
      <option value="">All Risk Levels</option>
      <option value="Critical">Critical</option>
      <option value="High">High</option>
      <option value="Medium">Medium</option>
      <option value="Low">Low</option>
    </select>
    <div className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-white/10 bg-[#242429] p-1" role="group" aria-label="Filter by risk">
      {RISK_CHIPS.map((chip) => {
        const active = riskFilter === chip.value;
        return (
          <button
            key={chip.label}
            type="button"
            aria-pressed={active}
            onClick={() => onRiskFilterChange(chip.value)}
            className={`min-h-[32px] rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] ${
              active
                ? 'bg-[#C7B8EA] text-[#0D0D10] font-semibold shadow-sm'
                : 'text-[#E4E4EA] hover:bg-white/[0.06]'
            }`}
          >
            {chip.label}
          </button>
        );
      })}
    </div>
  </Card>
);
