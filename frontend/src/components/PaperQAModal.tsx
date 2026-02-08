'use client';

import { useState, useCallback, useRef, useEffect } from 'react';
import { apiJsonPost } from '@/lib/api';
import type { QAMessage, QAResult } from '@/lib/types';

interface Props {
  arxivId: string | null;
  pdfUrl: string | null;
  title: string;
  onClose: () => void;
}

export default function PaperQAModal({ arxivId, pdfUrl, title, onClose }: Props) {
  const [messages, setMessages] = useState<QAMessage[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const handleAsk = useCallback(async () => {
    const question = input.trim();
    if (!question || loading) return;

    const userMsg: QAMessage = { role: 'user', content: question };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);
    setError('');

    try {
      const res = await apiJsonPost<QAResult>('/paper-qa', {
        question,
        arxiv_id: arxivId,
        pdf_url: pdfUrl,
        title,
        chat_history: messages.map((m) => ({ role: m.role, content: m.content })),
      });

      if (res.success) {
        setMessages((prev) => [...prev, { role: 'assistant', content: res.answer }]);
      } else {
        setError(res.answer || 'Failed to get answer.');
      }
    } catch {
      setError('Connection error. Please try again.');
    } finally {
      setLoading(false);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [input, loading, arxivId, pdfUrl, title, messages]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleAsk();
    }
  };

  return (
    <div className="modal-overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal-content qa-modal">
        <button className="modal-close" onClick={onClose}>×</button>

        <h3 style={{ fontSize: '1.1rem', fontWeight: 700, marginBottom: '.25rem', paddingRight: '2rem' }}>
          💬 Ask Questions
        </h3>
        <p className="qa-paper-title">{title}</p>

        {/* Chat area */}
        <div className="qa-chat-area">
          {messages.length === 0 && !loading && (
            <div className="qa-empty">
              <p>Ask anything about this paper.</p>
              <div className="qa-suggestions">
                <button className="qa-suggestion-chip" onClick={() => setInput('What is the main contribution of this paper?')}>
                  Main contribution?
                </button>
                <button className="qa-suggestion-chip" onClick={() => setInput('What methods are used?')}>
                  Methods used?
                </button>
                <button className="qa-suggestion-chip" onClick={() => setInput('What are the key results?')}>
                  Key results?
                </button>
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <div key={i} className={`qa-message qa-message-${msg.role}`}>
              <div className="qa-message-label">{msg.role === 'user' ? 'You' : 'AI'}</div>
              <div className="qa-message-content">{msg.content}</div>
            </div>
          ))}

          {loading && (
            <div className="qa-message qa-message-assistant">
              <div className="qa-message-label">AI</div>
              <div className="qa-message-content">
                <span className="qa-typing">
                  <span className="qa-dot" />
                  <span className="qa-dot" />
                  <span className="qa-dot" />
                </span>
              </div>
            </div>
          )}

          {error && (
            <div className="qa-error">{error}</div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* Input area */}
        <div className="qa-input-area">
          <input
            ref={inputRef}
            className="qa-input"
            type="text"
            placeholder="Ask a question about this paper..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={loading}
          />
          <button
            className="btn btn-primary qa-send-btn"
            onClick={handleAsk}
            disabled={!input.trim() || loading}
          >
            {loading ? '...' : '→'}
          </button>
        </div>
      </div>
    </div>
  );
}
