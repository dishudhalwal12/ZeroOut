import React, { useState } from 'react';
import { Send } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { Button, Card, ErrorBanner } from '../components/UI';
import { AssistantMessageList } from '../components/assistant/AssistantMessageList';
import type { Message } from '../components/assistant/AssistantMessageList';
import { SampleQuestions } from '../components/assistant/SampleQuestions';

/** AI decision assistant: grounded Q&A with structured evidence panels. */
export const AssistantPage: React.FC = () => {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      text: 'Welcome to the ZeroOut Decision Assistant. Ask an operational question about stockout risks, transferable surplus, expiry batches, or procurement planning.',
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
    <div className="space-y-6 max-w-5xl mx-auto">
      <div>
        <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">AI Decision Assistant</h1>
        <p className="text-sm text-[#B4B4BE]">
          Explainable supply-chain Q&amp;A — context-grounded with structured database evidence and automatic deterministic fallback (no clinical advice)
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <Card className="p-5 space-y-4 flex flex-col justify-between">
        <AssistantMessageList messages={messages} />

        {messages.length <= 1 && (
          <SampleQuestions disabled={loading} onSelect={(q) => void sendQuestion(q)} />
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="flex gap-2 pt-3 border-t border-white/10"
        >
          <input aria-label="Ask the decision assistant"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about stockout risks, surplus facilities, expiry, or procurement..."
            className="flex-1 px-3.5 py-2 text-sm border border-[#8E8E9A] rounded-xl focus:ring-2 focus:ring-[#C7B8EA] outline-none"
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
