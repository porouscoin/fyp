'use client';

import { useEffect, useState } from 'react';
import { createSSEStream } from '@/lib/api';
import type { ProgressEvent } from '@/lib/types';

const STEPS = [
  { key: 'fetch', label: 'Fetching paper' },
  { key: 'upload', label: 'Uploading PDF' },
  { key: 'extract', label: 'Extracting text' },
  { key: 'process', label: 'Processing content' },
  { key: 'cluster', label: 'Cluster analysis' },
  { key: 'similar', label: 'Finding similar papers' },
  { key: 'visualizations', label: 'Generating visualizations' },
  { key: 'finalize', label: 'Preparing results' },
];

export default function ProgressTracker({ sessionId }: { sessionId: string }) {
  const [events, setEvents] = useState<Record<string, ProgressEvent>>({});
  const [latestMsg, setLatestMsg] = useState('Starting analysis...');

  useEffect(() => {
    const es = createSSEStream(`/progress/${sessionId}`, (data: ProgressEvent) => {
      if (data.heartbeat || data.timeout_warning) {
        setLatestMsg(data.message || 'Processing...');
        return;
      }
      if (data.step) {
        setEvents((prev) => ({ ...prev, [data.step]: data }));
        setLatestMsg(data.message || '');
      }
    });
    return () => es.close();
  }, [sessionId]);

  const completedCount = STEPS.filter((s) => events[s.key]?.completed).length;
  const activeSteps = STEPS.filter((s) => s.key in events || events[s.key]?.completed);
  const visibleSteps = activeSteps.length > 0 ? activeSteps : STEPS.slice(0, 2);
  const pct = Math.round((completedCount / STEPS.length) * 100);

  return (
    <div className="card" style={{ marginBottom: '1.5rem' }}>
      <h3 className="card-title">Analysis Progress</h3>
      <div className="progress-bar" style={{ marginBottom: '1rem' }}>
        <div className="progress-fill" style={{ width: `${pct}%` }} />
      </div>
      <p style={{ fontSize: '.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>{latestMsg}</p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '.5rem' }}>
        {visibleSteps.map((step) => {
          const ev = events[step.key];
          const done = ev?.completed;
          const active = ev && !ev.completed;
          return (
            <div key={step.key} style={{ display: 'flex', alignItems: 'center', gap: '.5rem' }}>
              {done ? (
                <span className="material-symbols-outlined" style={{ color: 'var(--success)', fontSize: '1rem' }}>check</span>
              ) : active ? (
                <span className="spinner" style={{ width: 14, height: 14 }} />
              ) : (
                <span style={{ color: 'var(--border)', fontSize: '.9rem' }}>○</span>
              )}
              <span style={{ fontSize: '.85rem', color: done ? 'var(--success)' : active ? 'var(--text)' : 'var(--text-muted)' }}>
                {step.label}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
