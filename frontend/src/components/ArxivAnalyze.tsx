'use client';

import { useState } from 'react';
import { apiFormPost } from '@/lib/api';
import type { SearchResult } from '@/lib/types';

interface Props {
  disabled: boolean;
  onResult: (result: SearchResult) => void;
}

export default function ArxivAnalyze({ disabled, onResult }: Props) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);

  const handleLookup = async () => {
    if (!url.trim() || loading) return;
    setLoading(true);
    try {
      const res = await apiFormPost<SearchResult>('/arxiv-info', { paper_url: url });
      onResult(res);
    } catch (err: any) {
      console.error('Lookup error:', err);
      onResult({ error: 'Could not connect to the server. Please check your connection and try again.' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <div style={{ display: 'flex', gap: '.75rem', alignItems: 'flex-end' }}>
        <div style={{ flex: 1 }}>
          <label style={{ display: 'block', fontSize: '.85rem', fontWeight: 500, color: 'var(--text-muted)', marginBottom: '.5rem' }}>
            ArXiv URL or ID
          </label>
          <input
            className="input"
            placeholder="e.g., 2301.00001 or https://arxiv.org/abs/2301.00001"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleLookup()}
            disabled={disabled || loading}
          />
        </div>
        <button className="btn btn-primary" onClick={handleLookup} disabled={disabled || !url.trim() || loading}>
          {loading ? 'Looking up…' : 'Look Up'}
        </button>
      </div>
    </div>
  );
}
