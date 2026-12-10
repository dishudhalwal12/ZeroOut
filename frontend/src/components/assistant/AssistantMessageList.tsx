import React from 'react';
import { Badge, ZeroOutMark } from '../UI';

export interface ShortageEvidence {
  facility_name: string;
  medicine_name: string;
  risk_level: string;
  days_of_stock: number | null;
  contributing_factors: string;
  recommended_action: string;
}

export interface ExpiryEvidence {
  medicine_name: string;
  facility_name: string;
  days_remaining: number;
  quantity_at_risk: number;
  recommended_action: string;
}

export interface SupportingData {
  critical_shortages?: ShortageEvidence[];
  affected_facilities?: string[];
  expiring_batches?: ExpiryEvidence[];
}

export interface Message {
  role: 'user' | 'assistant';
  text: string;
  provider?: string;
  disclaimer?: string;
  supportingData?: SupportingData;
}

interface AssistantMessageListProps {
  messages: Message[];
}

/** Grounded decision-evidence panel (WHY • affected facilities • recommended action). */
const DecisionEvidence: React.FC<{ supportingData: SupportingData }> = ({ supportingData }) => (
  <details className="mt-3 rounded-xl border border-slate-200 bg-white/80 p-3">
    <summary className="cursor-pointer text-xs font-semibold text-brand-800">
      Decision Evidence (Why • Affected Facilities • Recommended Action)
    </summary>
    <div className="mt-2 space-y-3 text-xs text-slate-700">
      {(supportingData.critical_shortages || []).length > 0 && (
        <div>
          <p className="font-semibold text-slate-800">At-risk medicines (why)</p>
          <ul className="mt-1 space-y-2">
            {(supportingData.critical_shortages || []).slice(0, 4).map((s) => (
              <li key={`${s.facility_name}-${s.medicine_name}`}>
                <span className="font-medium">
                  {s.medicine_name} @ {s.facility_name}
                </span>{' '}
                — {s.risk_level} risk, {s.days_of_stock ?? '∞'} days of stock.
                <br />
                <span className="text-slate-600">Why: {s.contributing_factors}</span>
                <br />
                <span className="text-slate-600">Action: {s.recommended_action}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(supportingData.affected_facilities || []).length > 0 && (
        <div>
          <p className="font-semibold text-slate-800">Affected facilities</p>
          <p className="text-slate-600">
            {(supportingData.affected_facilities || []).join(', ')}
          </p>
        </div>
      )}
      {(supportingData.expiring_batches || []).length > 0 && (
        <div>
          <p className="font-semibold text-slate-800">Expiry actions</p>
          <ul className="mt-1 space-y-1">
            {(supportingData.expiring_batches || []).slice(0, 4).map((b) => (
              <li key={`${b.medicine_name}-${b.facility_name}-${b.days_remaining}`}>
                {b.medicine_name} @ {b.facility_name}: {b.quantity_at_risk} units at
                risk in {b.days_remaining} days →{' '}
                <span className="font-medium">{b.recommended_action}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  </details>
);

/** Chat transcript with grounded decision-evidence panels per assistant answer. */
export const AssistantMessageList: React.FC<AssistantMessageListProps> = ({ messages }) => (
  <div className="space-y-4 overflow-y-auto max-h-[480px] pr-1">
    {messages.map((m, idx) => (
      <div
        key={idx}
        className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
      >
        <div
          className={`max-w-[85%] rounded-2xl p-4 text-sm whitespace-pre-wrap ${
            m.role === 'user'
              ? 'bg-brand-800 text-white shadow-sm'
              : 'bg-white/70 backdrop-blur-md border border-slate-200/90 text-slate-800 shadow-sm'
          }`}
        >
          {m.role === 'assistant' && (
            <div className="flex items-center gap-2 mb-2">
              <ZeroOutMark className="h-7 w-7 shrink-0" />
              <Badge variant="navy">{m.provider}</Badge>
            </div>
          )}
          <div>{m.text}</div>
          {m.role === 'assistant' && m.supportingData && (
            <DecisionEvidence supportingData={m.supportingData} />
          )}
          {m.disclaimer && (
            <p className="mt-3 pt-2 border-t border-slate-200 text-[11px] text-slate-600">
              {m.disclaimer}
            </p>
          )}
        </div>
      </div>
    ))}
  </div>
);
