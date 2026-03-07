'use client';

import { useState } from 'react';
import { apiFormPost } from '@/lib/api';
import type { SearchResult } from '@/lib/types';

interface Props {
  disabled: boolean;
  onResult: (r: SearchResult) => void;
}

interface ParsedParams {
  keywords?: string;
  date_from?: number | null;
  date_to?: number | null;
  sort_by?: string;
}

export default function QuerySearch({ disabled, onResult }: Props) {
  const [query, setQuery] = useState('');
  const [maxResults, setMaxResults] = useState(20);
  const [loading, setLoading] = useState(false);
  const [parsed, setParsed] = useState<ParsedParams | null>(null);

  const handleSearch = async () => {
    if (!query.trim()) return;
    setLoading(true);
    setParsed(null);
    try {
      const res = await apiFormPost<SearchResult & { parsed?: ParsedParams }>('/search-query', {
        query: query.trim(),
        max_results: String(maxResults),
      });
      if (res.parsed) setParsed(res.parsed);
      onResult(res);
    } catch (err: any) {
      console.error('Query search error:', err);
      onResult({ error: 'Could not connect to the server. Please check your connection and try again.' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      {/* Description */}
      <p style={{ fontSize: '.85rem', color: 'var(--text-muted)', margin: 0 }}>
        Describe what you&apos;re looking for in plain English — topics, timeframe, or any other context.
        The AI will extract the best search parameters automatically.
      </p>

      {/* Example chips */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '.4rem' }}>
        {[
          'papers on diffusion models for image generation from 2022 to 2024',
          'latest research on large language model hallucinations',
          'graph neural networks applied to drug discovery',
        ].map((ex) => (
          <button
            key={ex}
            onClick={() => setQuery(ex)}
            disabled={disabled || loading}
            style={{
              padding: '4px 10px',
              fontSize: '.75rem',
              borderRadius: '999px',
              border: '1px solid var(--border)',
              background: 'var(--surface-alt)',
              color: 'var(--text-muted)',
              cursor: 'pointer',
              transition: 'border-color .15s',
            }}
          >
            {ex}
          </button>
        ))}
      </div>

      {/* Text area + results count */}
      <div style={{ display: 'flex', gap: '.75rem', alignItems: 'flex-end' }}>
        <div style={{ flex: 1 }}>
          <label style={{ display: 'block', fontSize: '.85rem', fontWeight: 500, color: 'var(--text-muted)', marginBottom: '.5rem' }}>
            Your query
          </label>
          <textarea
            className="input"
            rows={3}
            placeholder="e.g., I want papers about transformer models for medical imaging, published after 2021"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) handleSearch();
            }}
            disabled={disabled || loading}
            style={{ resize: 'vertical', lineHeight: 1.5 }}
          />
          <span style={{ fontSize: '.75rem', color: 'var(--text-muted)' }}>Ctrl+Enter to search</span>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '.5rem', alignItems: 'flex-end' }}>
          <div style={{ width: '90px' }}>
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
              disabled={disabled || loading}
            />
          </div>
          <button
            className="btn btn-primary"
            onClick={handleSearch}
            disabled={disabled || loading || !query.trim()}
            style={{ whiteSpace: 'nowrap' }}
          >
            {loading ? (
              <>
                <span className="spinner" style={{ width: 14, height: 14 }} />
                <span style={{ marginLeft: '.5rem' }}>Searching…</span>
              </>
            ) : (
              'Search'
            )}
          </button>
        </div>
      </div>

      {/* Parsed parameters chip row */}
      {parsed && !loading && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '.4rem', alignItems: 'center' }}>
          <span style={{ fontSize: '.75rem', color: 'var(--text-muted)' }}>Interpreted as:</span>
          {parsed.keywords && (
            <span style={chipStyle('var(--primary)')}>🔑 {parsed.keywords}</span>
          )}
          {(parsed.date_from || parsed.date_to) && (
            <span style={chipStyle('var(--accent)')}>
              📅 {parsed.date_from ?? '…'} – {parsed.date_to ?? 'present'}
            </span>
          )}
          {parsed.sort_by && (
            <span style={chipStyle('var(--text-muted)')}>
              {parsed.sort_by === 'date' ? '🕒 sorted by date' : '⭐ sorted by relevance'}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

function chipStyle(color: string): React.CSSProperties {
  return {
    padding: '3px 10px',
    fontSize: '.75rem',
    borderRadius: '999px',
    border: `1px solid ${color}`,
    color: color,
    background: 'transparent',
  };
}
