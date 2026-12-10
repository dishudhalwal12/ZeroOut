import React, { useState } from 'react';
import { ArrowUpRight, Send } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { Badge, Button, Card, ErrorBanner, ZeroOutMark } from '../components/UI';

interface ShortageEvidence {
  facility_name: string;
  medicine_name: string;
  risk_level: string;
  days_of_stock: number | null;
  contributing_factors: string;
  recommended_action: string;
}

interface ExpiryEvidence {
  medicine_name: string;
  facility_name: string;
  days_remaining: number;
  quantity_at_risk: number;
  recommended_action: string;
}

interface SupportingData {
  critical_shortages?: ShortageEvidence[];
  affected_facilities?: string[];
  expiring_batches?: ExpiryEvidence[];
}

interface Message {
  role: 'user' | 'assistant';
  text: string;
  provider?: string;
  disclaimer?: string;
  supportingData?: SupportingData;
}

const SAMPLE_QUESTIONS = [
  'Which medicines may run out in the next seven days?',
  'Which facilities have transferable surplus?',
  'Which medicines are approaching expiry?',
  'What should we purchase this month?',
  'What happens if medicine consumption increases by 30%?',
];

export const AssistantPage: React.FC = () => {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      text: 'Welcome to the ZeroOut Decision Assistant. Ask any operational question about stockout risks, transferable surplus, expiry batches, or procurement planning.',
      provider: 'Grounded Supply-Chain Intelligence',
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sendQuestion = async (questionText: string) => {
    const q = questionText.trim();
    if (!q) return;
    setMessages((prev) => [...prev, { role: 'user', text: q }]);
    setInput('');
    setLoading(true);
    setError(null);
    try {
      const res = await api.post('/api/assistant/chat', { question: q });
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: res.data.answer,
          provider: res.data.provider,
          disclaimer: res.data.disclaimer,
          supportingData: res.data.supporting_data,
        },
      ]);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">AI Decision Assistant</h1>
        <p className="text-sm text-slate-600">
          Explainable supply-chain Q&amp;A — context-grounded with structured database evidence and automatic deterministic fallback (no clinical advice)
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <Card className="p-5 space-y-4 flex flex-col justify-between">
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
                  <details className="mt-3 rounded-xl border border-slate-200 bg-white/80 p-3">
                    <summary className="cursor-pointer text-xs font-semibold text-brand-800">
                      Decision Evidence (Why • Affected Facilities • Recommended Action)
                    </summary>
                    <div className="mt-2 space-y-3 text-xs text-slate-700">
                      {(m.supportingData.critical_shortages || []).length > 0 && (
                        <div>
                          <p className="font-semibold text-slate-800">At-risk medicines (why)</p>
                          <ul className="mt-1 space-y-2">
                            {(m.supportingData.critical_shortages || []).slice(0, 4).map((s) => (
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
                      {(m.supportingData.affected_facilities || []).length > 0 && (
                        <div>
                          <p className="font-semibold text-slate-800">Affected facilities</p>
                          <p className="text-slate-600">
                            {(m.supportingData.affected_facilities || []).join(', ')}
                          </p>
                        </div>
                      )}
                      {(m.supportingData.expiring_batches || []).length > 0 && (
                        <div>
                          <p className="font-semibold text-slate-800">Expiry actions</p>
                          <ul className="mt-1 space-y-1">
                            {(m.supportingData.expiring_batches || []).slice(0, 4).map((b) => (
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

        {messages.length <= 1 && (
          <div className="grid gap-2 sm:grid-cols-2">
            {SAMPLE_QUESTIONS.map((q, idx) => (
              <button
                key={q}
                type="button"
                onClick={() => sendQuestion(q)}
                disabled={loading}
                className={`flex items-start justify-between gap-2 rounded-xl border border-slate-200 bg-white/70 p-3 text-left text-xs text-slate-700 shadow-sm transition-colors hover:border-brand-700 hover:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2 ${idx === SAMPLE_QUESTIONS.length - 1 ? 'sm:col-span-2' : ''}`}
              >
                <span>{q}</span>
                <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-slate-600" />
              </button>
            ))}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="flex gap-2 pt-3 border-t border-slate-200"
        >
          <input aria-label="Ask the decision assistant"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about stockout risks, surplus facilities, expiry, or procurement..."
            className="flex-1 px-3.5 py-2 text-sm border border-slate-500 rounded-xl focus:ring-2 focus:ring-brand-700 outline-none"
          />
          <Button type="submit" disabled={loading || !input.trim()}>
            <Send className="w-4 h-4" />
            {loading ? 'Analyzing...' : 'Ask'}
          </Button>
        </form>
      </Card>
    </div>
  );
};
