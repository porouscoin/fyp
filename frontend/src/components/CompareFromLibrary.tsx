'use client';

import { useState, useCallback, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import ReactMarkdown from 'react-markdown';
import { apiJsonPost } from '@/lib/api';
import { useLibrary } from '@/lib/LibraryContext';
import type { MultiQAMessage, MultiQASource, MultiQAResult } from '@/lib/types';

interface CompPaper {
  title: string;
  arxiv_id: string;
  pdf_url: string;
  authors: string[];
  published: string;
}

type PrepStatus = 'idle' | 'processing' | 'ready' | 'error';

const COLOR_A = '#4f8ef7';
const COLOR_B = '#f7a24f';

export default function CompareFromLibrary() {
  const router = useRouter();
  const { papers: libraryPapers } = useLibrary();

  const [paperA, setPaperA] = useState<CompPaper | null>(null);
  const [paperB, setPaperB] = useState<CompPaper | null>(null);
  const [picking, setPicking] = useState<'A' | 'B' | null>(null);

  const [statusA, setStatusA] = useState<PrepStatus>('idle');
  const [statusB, setStatusB] = useState<PrepStatus>('idle');

  const [messages, setMessages] = useState<MultiQAMessage[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const pollRef = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  const bothReady = statusA === 'ready' && statusB === 'ready';
  const bothSelected = !!paperA && !!paperB;

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages]);

  /* prepare embeddings */
  useEffect(() => {
    if (!paperA || !paperB) return;
    const startPrep = async () => {
      try {
        const res = await apiJsonPost<{ statuses: Record<string, string> }>(
          '/paper-qa/multi/prepare',
          {
            paper_a: { arxiv_id: paperA.arxiv_id || null, pdf_url: paperA.pdf_url || null, title: paperA.title },
            paper_b: { arxiv_id: paperB.arxiv_id || null, pdf_url: paperB.pdf_url || null, title: paperB.title },
            question: '',
          },
        );
        for (const [key, val] of Object.entries(res.statuses)) {
          const status: PrepStatus = val === 'ready' ? 'ready' : val.startsWith('error') ? 'error' : 'processing';
          if (key === (paperA.arxiv_id || paperA.pdf_url)) setStatusA(status);
          if (key === (paperB.arxiv_id || paperB.pdf_url)) setStatusB(status);
          if (status === 'processing') schedulePoll(key);
        }
      } catch { /* ignore */ }
    };
    startPrep();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paperA, paperB]);

  const schedulePoll = useCallback((paperKey: string) => {
    if (pollRef.current[paperKey]) return;
    const poll = async () => {
      const ref = [paperA, paperB].find((p) => p && (p.arxiv_id || p.pdf_url) === paperKey);
      if (!ref) return;
      const otherRef = ref === paperA ? paperB : paperA;
      try {
        const res = await apiJsonPost<{ statuses: Record<string, string> }>(
          '/paper-qa/multi/prepare',
          {
            paper_a: { arxiv_id: ref.arxiv_id || null, pdf_url: ref.pdf_url || null, title: ref.title },
            paper_b: { arxiv_id: otherRef?.arxiv_id || null, pdf_url: otherRef?.pdf_url || null, title: otherRef?.title || '' },
            question: '',
          },
        );
        const val = res.statuses[paperKey];
        if (!val || val === 'ready') {
          const setter = paperKey === (paperA?.arxiv_id || paperA?.pdf_url) ? setStatusA : setStatusB;
          setter('ready');
          delete pollRef.current[paperKey];
        } else if (val.startsWith('error')) {
          const setter = paperKey === (paperA?.arxiv_id || paperA?.pdf_url) ? setStatusA : setStatusB;
          setter('error');
          delete pollRef.current[paperKey];
        } else {
          pollRef.current[paperKey] = setTimeout(poll, 5000);
        }
      } catch {
        pollRef.current[paperKey] = setTimeout(poll, 6000);
      }
    };
    pollRef.current[paperKey] = setTimeout(poll, 4000);
  }, [paperA, paperB]);

  useEffect(() => { return () => { Object.values(pollRef.current).forEach(clearTimeout); }; }, []);

  /* ask */
  const handleAsk = useCallback(async () => {
    const question = input.trim();
    if (!question || loading || !bothReady || !paperA || !paperB) return;
    const userMsg: MultiQAMessage = { role: 'user', content: question };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);
    setError('');
    try {
      const res = await apiJsonPost<MultiQAResult>('/paper-qa/multi', {
        paper_a: { arxiv_id: paperA.arxiv_id || null, pdf_url: paperA.pdf_url || null, title: paperA.title },
        paper_b: { arxiv_id: paperB.arxiv_id || null, pdf_url: paperB.pdf_url || null, title: paperB.title },
        question,
        chat_history: messages.map((m) => ({ role: m.role, content: m.content })),
      });
      if (res.success) {
        setMessages((prev) => [...prev, { role: 'assistant', content: res.answer, sources: res.sources }]);
      } else {
        setError(res.answer || 'Something went wrong.');
      }
    } catch { setError('Connection error. Please try again.'); }
    finally { setLoading(false); setTimeout(() => inputRef.current?.focus(), 50); }
  }, [input, loading, bothReady, paperA, paperB, messages]);

  const handleKeyDown = (e: React.KeyboardEvent) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleAsk(); } };

  const selectFromLibrary = (paper: typeof libraryPapers[0]) => {
    const cp: CompPaper = { title: paper.title, arxiv_id: paper.arxiv_id, pdf_url: paper.pdf_url, authors: paper.authors, published: paper.published };
    if (picking === 'A') { setPaperA(cp); setStatusA('idle'); }
    else if (picking === 'B') { setPaperB(cp); setStatusB('idle'); }
    setPicking(null);
    setMessages([]);
  };

  const handleReset = () => {
    setPaperA(null); setPaperB(null);
    setStatusA('idle'); setStatusB('idle');
    setMessages([]); setInput(''); setError('');
    setPicking(null);
  };

  const presets = [
    { label: 'Compare methodology', q: 'Compare the methodology and approach used in these two papers.' },
    { label: 'Compare results', q: 'Compare the results and performance reported in these two papers.' },
    { label: 'Key differences', q: 'What are the key differences between these two papers?' },
    { label: 'Limitations', q: 'What are the limitations discussed in each paper?' },
  ];

  const statusDot = (s: PrepStatus): React.CSSProperties => ({
    width: '8px', height: '8px', borderRadius: '50%', display: 'inline-block', flexShrink: 0,
    background: s === 'ready' ? '#4fd18e' : s === 'error' ? '#f74f4f' : s === 'processing' ? '#f7a24f' : 'var(--border)',
  });
  const statusLabel = (s: PrepStatus) =>
    s === 'ready' ? 'Ready' : s === 'processing' ? 'Preparing...' : s === 'error' ? 'Error' : 'Waiting';

  return (
    <div className="compare-tab">
      {/* Header */}
      <div className="compare-header">
        <h2 className="compare-title">Compare Papers</h2>
        {bothSelected && (
          <button className="btn btn-ghost" onClick={handleReset} style={{ fontSize: '.82rem' }}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>
            Start over
          </button>
        )}
      </div>

      {/* Paper Slots */}
      <div className="compare-slots">
        {/* Slot A */}
        <div
          className={`compare-slot ${picking === 'A' ? 'active' : ''}`}
          style={{ borderColor: picking === 'A' ? COLOR_A : undefined }}
          onClick={() => { if (!paperA) { setPicking('A'); } }}
        >
          <div className="compare-slot-badge" style={{ background: COLOR_A }}>A</div>
          <div className="compare-slot-body">
            {paperA ? (
              <>
                <span className="compare-slot-title">{paperA.title}</span>
                <div className="compare-slot-meta">
                  <span style={statusDot(statusA)} /> {statusLabel(statusA)}
                  {paperA.authors.length > 0 && <span className="compare-slot-authors">{paperA.authors.slice(0, 2).join(', ')}{paperA.authors.length > 2 ? ' et al.' : ''}</span>}
                </div>
              </>
            ) : (
              <span className="compare-slot-placeholder">Click to select Paper A</span>
            )}
          </div>
          {paperA && (
            <button
              className="compare-slot-clear"
              onClick={(e) => { e.stopPropagation(); setPaperA(null); setStatusA('idle'); setMessages([]); }}
              title="Remove paper"
            >
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
            </button>
          )}
        </div>

        <div className="compare-vs">VS</div>

        {/* Slot B */}
        <div
          className={`compare-slot ${picking === 'B' ? 'active' : ''}`}
          style={{ borderColor: picking === 'B' ? COLOR_B : undefined }}
          onClick={() => { if (!paperB) { setPicking('B'); } }}
        >
          <div className="compare-slot-badge" style={{ background: COLOR_B }}>B</div>
          <div className="compare-slot-body">
            {paperB ? (
              <>
                <span className="compare-slot-title">{paperB.title}</span>
                <div className="compare-slot-meta">
                  <span style={statusDot(statusB)} /> {statusLabel(statusB)}
                  {paperB.authors.length > 0 && <span className="compare-slot-authors">{paperB.authors.slice(0, 2).join(', ')}{paperB.authors.length > 2 ? ' et al.' : ''}</span>}
                </div>
              </>
            ) : (
              <span className="compare-slot-placeholder">Click to select Paper B</span>
            )}
          </div>
          {paperB && (
            <button
              className="compare-slot-clear"
              onClick={(e) => { e.stopPropagation(); setPaperB(null); setStatusB('idle'); setMessages([]); }}
              title="Remove paper"
            >
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
            </button>
          )}
        </div>
      </div>

      {/* Library paper picker */}
      <AnimatePresence>
        {picking && (
          <motion.div
            key="library-picker"
            initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.2 }}
            className="compare-panel"
          >
            <div className="compare-panel-header">
              <span>Select Paper {picking} from Library</span>
              <button className="btn btn-ghost btn-sm" onClick={() => setPicking(null)}>Cancel</button>
            </div>
            {libraryPapers.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '2rem 1rem' }}>
                <p style={{ color: 'var(--text-muted)', marginBottom: '1rem' }}>Your library is empty. Add papers from the Home page first.</p>
                <button className="library-add-btn" onClick={() => router.push('/search')}>Go to Home</button>
              </div>
            ) : (
              <div className="compare-search-results">
                {libraryPapers.map((paper) => {
                  const isA = paperA?.arxiv_id === paper.arxiv_id;
                  const isB = paperB?.arxiv_id === paper.arxiv_id;
                  const isDisabled = isA || isB;
                  return (
                    <div
                      key={paper.arxiv_id}
                      className={`compare-search-item ${isDisabled ? 'selected' : ''}`}
                      onClick={() => { if (!isDisabled) selectFromLibrary(paper); }}
                      style={{ opacity: isDisabled ? 0.5 : 1, cursor: isDisabled ? 'not-allowed' : 'pointer' }}
                    >
                      <div className="compare-search-item-title">
                        {isA && <span style={{ color: COLOR_A, fontWeight: 700, marginRight: '.3rem' }}>A</span>}
                        {isB && <span style={{ color: COLOR_B, fontWeight: 700, marginRight: '.3rem' }}>B</span>}
                        {paper.title}
                      </div>
                      <div className="compare-search-item-meta">
                        {paper.authors.slice(0, 2).join(', ')}{paper.authors.length > 2 ? ' et al.' : ''} · {paper.published}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Error */}
      {error && (
        <div className="compare-error">
          {error}
          <button onClick={() => setError('')} style={{ background: 'none', border: 'none', color: '#f74f4f', cursor: 'pointer', marginLeft: '.5rem', fontWeight: 600 }}>x</button>
        </div>
      )}

      {/* Chat */}
      {bothSelected && (
        <motion.div
          initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
          className="compare-chat"
        >
          <div className="compare-chat-status">
            <span style={{ display: 'flex', alignItems: 'center', gap: '.4rem' }}>
              <span style={statusDot(statusA)} /> Paper A: {statusLabel(statusA)}
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: '.4rem' }}>
              <span style={statusDot(statusB)} /> Paper B: {statusLabel(statusB)}
            </span>
          </div>

          <div className="compare-chat-presets">
            {presets.map((p) => (
              <button
                key={p.label}
                className="compare-preset-btn"
                onClick={() => setInput(p.q)}
                disabled={!bothReady}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="compare-chat-messages">
            {messages.length === 0 && (
              <div className="compare-chat-empty">
                <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" style={{ opacity: .3 }}>
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
                <p>{bothReady ? 'Both papers are ready — ask a question to compare them.' : 'Preparing paper embeddings...'}</p>
              </div>
            )}

            {messages.map((msg, i) => (
              <div key={i}>
                {msg.role === 'user' && (
                  <div className="compare-msg-user">
                    <div className="compare-msg-user-bubble">{msg.content}</div>
                  </div>
                )}
                {msg.role === 'assistant' && (
                  <div className="compare-msg-assistant">
                    <ReactMarkdown>{msg.content}</ReactMarkdown>
                    {msg.sources && msg.sources.length > 0 && (
                      <details style={{ marginTop: '.75rem' }}>
                        <summary style={{ fontSize: '.75rem', color: 'var(--text-muted)', cursor: 'pointer' }}>
                          {msg.sources.length} source excerpt{msg.sources.length !== 1 ? 's' : ''}
                        </summary>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '.4rem', marginTop: '.5rem' }}>
                          {msg.sources.map((s: MultiQASource, si: number) => (
                            <div key={si} className="compare-source-excerpt" style={{ borderLeftColor: s.paper_label === 'A' ? COLOR_A : COLOR_B }}>
                              <span style={{ fontWeight: 600, color: 'var(--text)' }}>[{s.index}] p.{s.page}</span>{' '}
                              {s.snippet}
                            </div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                )}
              </div>
            ))}

            {loading && (
              <div className="compare-msg-loading">
                <span className="compare-dots"><span /><span /><span /></span>
                Comparing papers...
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <div className="compare-chat-input">
            <input
              ref={inputRef} type="text"
              placeholder={!bothReady ? 'Waiting for papers to be ready...' : 'Ask something to compare these papers...'}
              value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={handleKeyDown}
              disabled={!bothReady || loading}
              className="input"
              style={{ flex: 1, opacity: bothReady ? 1 : 0.5 }}
            />
            <button
              onClick={handleAsk}
              disabled={!bothReady || loading || !input.trim()}
              className="btn btn-primary"
              style={{ flexShrink: 0 }}
            >
              {loading ? '...' : 'Ask'}
            </button>
          </div>
        </motion.div>
      )}

      {/* Empty state */}
      {!bothSelected && !picking && (
        <div className="compare-empty">
          {libraryPapers.length < 2 ? (
            <>
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" style={{ opacity: .25 }}>
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>
              </svg>
              <p>You need at least 2 papers in your library to compare. Add papers from the Home page.</p>
              <button className="library-add-btn" onClick={() => router.push('/search')} style={{ marginTop: '.75rem' }}>Go to Home</button>
            </>
          ) : (
            <>
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" style={{ opacity: .25 }}>
                <rect x="2" y="3" width="8" height="18" rx="1"/><rect x="14" y="3" width="8" height="18" rx="1"/>
                <path d="M10 9h4" /><path d="M10 15h4" />
              </svg>
              <p>Click on a paper slot above to select papers from your library for comparison.</p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
