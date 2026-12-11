import React from 'react';
import { ArrowUpRight } from 'lucide-react';

export const SAMPLE_QUESTIONS = [
  'Which medicines may run out in the next seven days?',
  'Which facilities have transferable surplus?',
  'Which medicines are approaching expiry?',
  'What should we purchase this month?',
  'What happens if medicine consumption increases by 30%?',
];

interface SampleQuestionsProps {
  disabled: boolean;
  onSelect: (question: string) => void;
}

/** One-tap example questions shown before the first assistant answer. */
export const SampleQuestions: React.FC<SampleQuestionsProps> = ({ disabled, onSelect }) => (
  <div className="grid gap-2 sm:grid-cols-2">
    {SAMPLE_QUESTIONS.map((q, idx) => (
      <button
        key={q}
        type="button"
        onClick={() => onSelect(q)}
        disabled={disabled}
        className={`flex items-start justify-between gap-2 rounded-xl border border-white/10 bg-[#1B1B1F] p-3 text-left text-xs text-[#E4E4EA] shadow-sm transition-colors hover:border-[#C7B8EA] hover:bg-[#2A2438] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] ${idx === SAMPLE_QUESTIONS.length - 1 ? 'sm:col-span-2' : ''}`}
      >
        <span>{q}</span>
        <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-[#C8E2B1]" />
      </button>
    ))}
  </div>
);
