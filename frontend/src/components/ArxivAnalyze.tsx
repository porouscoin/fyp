'use client';

import { useState } from 'react';
import { apiFormPost } from '@/lib/api';
import type { AnalysisResult } from '@/lib/types';

interface Props {
  disabled: boolean;
  onStart: (sessionId: string) => void;
  onComplete: (result: AnalysisResult) => void;
}

export default function ArxivAnalyze({ disabled, onStart, onComplete }: Props) {
  const [url, setUrl] = useState('');

  const handleAnalyze = async () => {
    if (!url.trim()) return;
    const sid = `arxiv_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`;
    onStart(sid);

    try {
      const res = await apiFormPost<AnalysisResult>('/analyze', {
        paper_url: url,
        session_id: sid,
      });
      onComplete(res);
    } catch (err: any) {
      onComplete({ error: err.message } as AnalysisResult);
    }
  };

  return (
    <div>
      <h3 className="card-title">🔗 Analyze ArXiv Paper</h3>
      <div style={{ display: 'flex', gap: '.75rem' }}>
        <input
          className="input"
          placeholder="Enter ArXiv URL or ID (e.g., 2301.00001 or https://arxiv.org/abs/2301.00001)"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleAnalyze()}
          disabled={disabled}
        />
        <button className="btn btn-primary" onClick={handleAnalyze} disabled={disabled || !url.trim()}>
          🔬 Analyze
        </button>
      </div>
    </div>
  );
}
