import React, { useState } from 'react';
import { Bot, Send, Sparkles } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { Badge, Button, Card, ErrorBanner } from '../components/UI';

interface Message {
  role: 'user' | 'assistant';
  text: string;
  provider?: string;
  disclaimer?: string;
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
        <p className="text-sm text-slate-500">
          Explainable supply-chain Q&amp;A grounded strictly in live database calculations (never invents inventory or clinical advice)
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <div className="flex flex-wrap gap-2">
        {SAMPLE_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => sendQuestion(q)}
            disabled={loading}
            className="text-xs px-3 py-1.5 rounded-full bg-white border border-slate-300 hover:border-brand-600 hover:bg-brand-50 text-slate-700 transition-colors flex items-center gap-1.5"
          >
            <Sparkles className="w-3 h-3 text-brand-700" />
            {q}
          </button>
        ))}
      </div>

      <Card className="p-5 space-y-4 min-h-[380px] flex flex-col justify-between">
        <div className="space-y-4 overflow-y-auto max-h-[480px] pr-1">
          {messages.map((m, idx) => (
            <div
              key={idx}
              className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[85%] rounded-xl p-4 text-sm whitespace-pre-wrap ${
                  m.role === 'user'
                    ? 'bg-brand-800 text-white'
                    : 'bg-slate-50 border border-slate-200 text-slate-800'
                }`}
              >
                {m.role === 'assistant' && (
                  <div className="flex items-center gap-2 mb-2">
                    <Bot className="w-4 h-4 text-brand-700" />
                    <Badge variant="navy">{m.provider}</Badge>
                  </div>
                )}
                <div>{m.text}</div>
                {m.disclaimer && (
                  <p className="mt-3 pt-2 border-t border-slate-200 text-[11px] text-slate-500">
                    {m.disclaimer}
                  </p>
                )}
              </div>
            </div>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="flex gap-2 pt-3 border-t border-slate-200"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about stockout risks, surplus facilities, expiry, or procurement..."
            className="flex-1 px-3.5 py-2 text-sm border border-slate-300 rounded-lg focus:ring-2 focus:ring-brand-600 outline-none"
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
