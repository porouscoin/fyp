'use client';

import { useState, useCallback, useRef } from 'react';
import { apiStreamPost } from '@/lib/api';
import type { SectionSummary } from '@/lib/types';

export default function SummaryPanel({
  arxivId,
  pdfUrl,
  title,
}: {
  arxivId: string | null;
  pdfUrl: string | null;
  title: string;
}) {
  const [sections, setSections] = useState<SectionSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState('');
  const abortRef = useRef<AbortController | null>(null);

  const handleSummarize = useCallback(() => {
    setLoading(true);
    setError('');
    setSections([]);
    setStatusMsg('Starting summarisation...');
    setProgress(0);

    abortRef.current = apiStreamPost(
      '/summarize-sections-stream',
      {
        arxiv_id: arxivId,
        pdf_url: pdfUrl,
        title,
        session_id: `summary_${Date.now()}`,
        existing_sections: [],
      },
      (event) => {
        if (event.type === 'section' && event.section) {
          setSections((prev) => {
            const exists = prev.some((s) => s.title === event.section.title);
            if (exists) return prev;
            return [...prev, { title: event.section.title, summary: event.section.summary }];
          });
        }
        if (event.message) setStatusMsg(event.message);
        if (event.progress != null) setProgress(event.progress);
        if (event.type === 'complete') {
          setLoading(false);
          setStatusMsg('');
        }
        if (event.type === 'error') {
          setError(event.message || 'Summarisation failed');
          setLoading(false);
          setStatusMsg('');
        }
      },
      (err) => {
        setError(err.message || 'Connection error');
        setLoading(false);
        setStatusMsg('');
      },
    );
  }, [arxivId, pdfUrl, title]);

  return (
    <div className="card">
      <h3 className="card-title">Section Summaries</h3>

      {sections.length === 0 && !loading && !error && (
        <div style={{ textAlign: 'center', padding: '2rem 0' }}>
          <p style={{ color: 'var(--text-muted)', marginBottom: '1rem' }}>
            Generate AI-powered section summaries for this paper
          </p>
          <button className="btn btn-primary" onClick={handleSummarize}>
            Generate Summaries
          </button>
        </div>
      )}

      {loading && (
        <div style={{ marginBottom: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '.75rem', marginBottom: '.5rem' }}>
            <span className="spinner" />
            <span style={{ color: 'var(--text-muted)', fontSize: '.85rem' }}>{statusMsg}</span>
          </div>
          {progress > 0 && (
            <div style={{ background: 'var(--surface-alt)', borderRadius: '6px', height: '6px', overflow: 'hidden' }}>
              <div style={{ width: `${progress}%`, height: '100%', background: 'var(--primary)', borderRadius: '6px', transition: 'width .3s ease' }} />
            </div>
          )}
        </div>
      )}

      {error && (
        <div style={{ padding: '1rem', color: 'var(--error)', marginBottom: '1rem' }}>
          {error}
          <button className="btn btn-secondary" style={{ marginLeft: '1rem' }} onClick={handleSummarize}>
            Retry
          </button>
        </div>
      )}

      {sections.map((section, i) => {
        const bullets = section.summary
          .split('\n')
          .map((l) => l.replace(/^[-•*]\s*/, '').trim())
          .filter(Boolean);
        return (
          <div key={i} className="section-card" style={{ animation: 'fadeSlideIn .4s ease' }}>
            <div className="section-title">{section.title}</div>
            <ul style={{ fontSize: '.9rem', lineHeight: 1.6, paddingLeft: '1.25rem', margin: 0, listStyleType: 'disc' }}>
              {bullets.map((b, j) => (
                <li key={j} style={{ marginBottom: '.35rem' }}>{b}</li>
              ))}
            </ul>
          </div>
        );
      })}

      {sections.length > 0 && !loading && (
        <button className="btn btn-secondary" style={{ marginTop: '1rem' }} onClick={handleSummarize}>
          <span className="material-symbols-outlined" style={{ verticalAlign: 'middle', fontSize: '1.1rem' }}>refresh</span> Regenerate
        </button>
      )}
    </div>
  );
}
