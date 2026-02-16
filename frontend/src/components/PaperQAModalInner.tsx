'use client';

import { useState, useCallback, useRef, useEffect, useMemo } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/esm/Page/AnnotationLayer.css';
import 'react-pdf/dist/esm/Page/TextLayer.css';
import { apiJsonPost } from '@/lib/api';
import type { QAMessage, QAResult, QASource } from '@/lib/types';

// Configure pdf.js worker (v3 uses .js, not .mjs)
pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.js`;

interface Props {
  arxivId: string | null;
  pdfUrl: string | null;
  title: string;
  onClose: () => void;
}

export default function PaperQAModalInner({ arxivId, pdfUrl, title, onClose }: Props) {
  const [messages, setMessages] = useState<QAMessage[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // PDF state
  const [numPages, setNumPages] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [pdfError, setPdfError] = useState('');
  const [highlightPages, setHighlightPages] = useState<Set<number>>(new Set());
  const [activeSources, setActiveSources] = useState<QASource[]>([]);

  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const pageRefs = useRef<Map<number, HTMLDivElement>>(new Map());

  // Build PDF URL through the backend proxy to avoid CORS
  const pdfProxyUrl = useMemo(() => {
    const params = new URLSearchParams();
    if (arxivId) params.set('arxiv_id', arxivId);
    if (pdfUrl) params.set('pdf_url', pdfUrl);
    const base = `${window.location.protocol}//${window.location.hostname}:8000`;
    return `${base}/api/pdf-proxy?${params.toString()}`;
  }, [arxivId, pdfUrl]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  // Scroll PDF to a specific page
  const scrollToPage = useCallback((page: number) => {
    setCurrentPage(page);
    const el = pageRefs.current.get(page);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, []);

  // Highlight text in the PDF text layer for a given page
  const highlightTextInPage = useCallback((pageNum: number, sources: QASource[]) => {
    setTimeout(() => {
      const pageEl = pageRefs.current.get(pageNum);
      if (!pageEl) return;

      // Clear previous highlights
      pageEl.querySelectorAll('.qa-text-highlight').forEach((el) => {
        const parent = el.parentNode;
        if (parent) {
          parent.replaceChild(document.createTextNode(el.textContent || ''), el);
          parent.normalize();
        }
      });

      const textLayer = pageEl.querySelector('.react-pdf__Page__textContent');
      if (!textLayer) return;

      const spans = textLayer.querySelectorAll('span');
      const pageSources = sources.filter((s) => s.page === pageNum);

      for (const source of pageSources) {
        const words = source.text.split(/\s+/).filter((w) => w.length > 2);
        const phrases: string[] = [];
        for (let i = 0; i < words.length - 4; i += 8) {
          phrases.push(words.slice(i, i + 5).join(' ').toLowerCase());
        }

        spans.forEach((span) => {
          const spanText = (span.textContent || '').toLowerCase();
          if (spanText.length < 3) return;

          for (const phrase of phrases) {
            if (spanText.includes(phrase.slice(0, 20))) {
              span.classList.add('qa-text-highlight');
              break;
            }
          }
        });
      }
    }, 300);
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
        const sources = res.sources || [];
        const assistantMsg: QAMessage = { role: 'assistant', content: res.answer, sources };
        setMessages((prev) => [...prev, assistantMsg]);

        const pages = new Set(sources.map((s) => s.page));
        setHighlightPages(pages);
        setActiveSources(sources);

        if (sources.length > 0) {
          const firstPage = Math.min(...sources.map((s) => s.page));
          scrollToPage(firstPage);
          sources.forEach((s) => highlightTextInPage(s.page, sources));
        }
      } else {
        setError(res.answer || 'Failed to get answer.');
      }
    } catch {
      setError('Connection error. Please try again.');
    } finally {
      setLoading(false);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [input, loading, arxivId, pdfUrl, title, messages, scrollToPage, highlightTextInPage]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleAsk();
    }
  };

  const onDocumentLoadSuccess = ({ numPages: n }: { numPages: number }) => {
    setNumPages(n);
    setPdfError('');
  };

  const onDocumentLoadError = () => {
    setPdfError('Failed to load PDF. The paper may not be available for viewing.');
  };

  const onPageTextLoadSuccess = useCallback((pageNum: number) => {
    if (activeSources.length > 0) {
      highlightTextInPage(pageNum, activeSources);
    }
  }, [activeSources, highlightTextInPage]);

  return (
    <div className="qa-split-overlay">
      <button className="qa-split-close" onClick={onClose}><span className="material-symbols-outlined" style={{ verticalAlign: 'middle', fontSize: '1.1rem' }}>close</span> Close</button>

      <div className="qa-split-container">
        {/* ════ LEFT: PDF Viewer ════ */}
        <div className="qa-pdf-panel">
          <div className="qa-pdf-toolbar">
            <span className="qa-pdf-title">{title}</span>
            <div className="qa-pdf-nav">
              <button
                className="qa-pdf-nav-btn"
                disabled={currentPage <= 1}
                onClick={() => scrollToPage(Math.max(1, currentPage - 1))}
              >
                ‹
              </button>
              <span className="qa-pdf-page-info">
                {currentPage} / {numPages || '—'}
              </span>
              <button
                className="qa-pdf-nav-btn"
                disabled={currentPage >= numPages}
                onClick={() => scrollToPage(Math.min(numPages, currentPage + 1))}
              >
                ›
              </button>
            </div>
          </div>

          <div className="qa-pdf-scroll">
            {pdfError ? (
              <div className="qa-pdf-error">{pdfError}</div>
            ) : (
              <Document
                file={pdfProxyUrl}
                onLoadSuccess={onDocumentLoadSuccess}
                onLoadError={onDocumentLoadError}
                loading={<div className="qa-pdf-loading"><span className="spinner" /> Loading PDF...</div>}
              >
                {Array.from({ length: numPages }, (_, i) => i + 1).map((pageNum) => (
                  <div
                    key={pageNum}
                    ref={(el) => { if (el) pageRefs.current.set(pageNum, el); }}
                    className={`qa-pdf-page-wrapper ${highlightPages.has(pageNum) ? 'qa-page-highlighted' : ''}`}
                    id={`qa-page-${pageNum}`}
                  >
                    {highlightPages.has(pageNum) && (
                      <div className="qa-page-source-badge"><span className="material-symbols-outlined" style={{ verticalAlign: 'middle', fontSize: '.9rem' }}>push_pin</span> Source (p.{pageNum})</div>
                    )}
                    <Page
                      pageNumber={pageNum}
                      width={550}
                      renderTextLayer={true}
                      renderAnnotationLayer={true}
                      onRenderSuccess={() => onPageTextLoadSuccess(pageNum)}
                    />
                  </div>
                ))}
              </Document>
            )}
          </div>
        </div>

        {/* ════ RIGHT: Chat Panel ════ */}
        <div className="qa-chat-panel">
          <div className="qa-chat-header">
            <h3><span className="material-symbols-outlined" style={{ verticalAlign: 'middle', fontSize: '1.2rem' }}>chat</span> Ask Questions</h3>
          </div>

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

                {msg.sources && msg.sources.length > 0 && (
                  <div className="qa-sources">
                    <div className="qa-sources-label"><span className="material-symbols-outlined" style={{ verticalAlign: 'middle', fontSize: '.9rem' }}>description</span> Sources</div>
                    {msg.sources.map((src, j) => (
                      <button
                        key={j}
                        className="qa-source-chip"
                        onClick={() => {
                          setHighlightPages(new Set(msg.sources!.map((s) => s.page)));
                          setActiveSources(msg.sources!);
                          scrollToPage(src.page);
                          highlightTextInPage(src.page, msg.sources!);
                        }}
                      >
                        <span className="qa-source-page">p.{src.page}</span>
                        <span className="qa-source-snippet">{src.snippet}</span>
                      </button>
                    ))}
                  </div>
                )}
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

            {error && <div className="qa-error">{error}</div>}
            <div ref={bottomRef} />
          </div>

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
    </div>
  );
}
