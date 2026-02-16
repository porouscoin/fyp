'use client';

import { useState } from 'react';
import { apiFormPost } from '@/lib/api';
import type { SearchResult } from '@/lib/types';

interface Props {
  disabled: boolean;
  onResult: (r: SearchResult) => void;
  onAnalyze: (url: string) => void;
}

export default function KeywordSearch({ disabled, onResult }: Props) {
  const [keywords, setKeywords] = useState('');
  const [maxResults, setMaxResults] = useState(20);
  const [loading, setLoading] = useState(false);

  const handleSearch = async () => {
    if (!keywords.trim()) return;
    setLoading(true);
    try {
      const res = await apiFormPost<SearchResult>('/search-keywords', {
        keywords,
        max_results: String(maxResults),
      });
      onResult(res);
    } catch (err: any) {
      onResult({ error: err.message });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <div style={{ display: 'flex', gap: '.75rem', alignItems: 'flex-end' }}>
        <div style={{ flex: 1 }}>
          <label style={{ display: 'block', fontSize: '.85rem', fontWeight: 500, color: 'var(--text-muted)', marginBottom: '.5rem' }}>
            Search keywords
          </label>
          <input
            className="input"
            placeholder="e.g., transformer attention mechanism"
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
            disabled={disabled}
          />
        </div>
        <div style={{ width: '100px' }}>
          <label style={{ display: 'block', fontSize: '.85rem', fontWeight: 500, color: 'var(--text-muted)', marginBottom: '.5rem' }}>
            Results
          </label>
          <input
            className="input"
            type="number"
            min={1}
            max={100}
            value={maxResults}
            onChange={(e) => setMaxResults(Number(e.target.value))}
            disabled={disabled}
          />
        </div>
        <button className="btn btn-primary" onClick={handleSearch} disabled={disabled || loading || !keywords.trim()}>
          {loading ? <span className="spinner" /> : 'Search'}
        </button>
      </div>
    </div>
  );
}
