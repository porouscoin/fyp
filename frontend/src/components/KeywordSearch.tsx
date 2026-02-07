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
      <h3 className="card-title">🔍 Search by Keywords</h3>
      <div style={{ display: 'flex', gap: '.75rem', marginBottom: '1rem' }}>
        <input
          className="input"
          placeholder="Enter keywords (e.g., transformer attention mechanism)"
          value={keywords}
          onChange={(e) => setKeywords(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
          disabled={disabled}
        />
        <input
          className="input"
          type="number"
          min={1}
          max={100}
          value={maxResults}
          onChange={(e) => setMaxResults(Number(e.target.value))}
          style={{ width: '100px' }}
          disabled={disabled}
        />
      </div>
      <button className="btn btn-primary" onClick={handleSearch} disabled={disabled || loading || !keywords.trim()}>
        {loading ? <span className="spinner" /> : '🔍'} Search
      </button>
    </div>
  );
}
