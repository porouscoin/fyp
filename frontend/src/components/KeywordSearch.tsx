'use client';

import { useState } from 'react';
import { apiFormPost } from '@/lib/api';
import type { SearchResult } from '@/lib/types';

interface Props {
  disabled: boolean;
  onResult: (r: SearchResult) => void;
  onAnalyze: (url: string) => void;
}

const CATEGORIES = [
  { value: '', label: 'All categories' },
  { value: 'cs.AI', label: 'cs.AI — Artificial Intelligence' },
  { value: 'cs.LG', label: 'cs.LG — Machine Learning' },
  { value: 'cs.CV', label: 'cs.CV — Computer Vision' },
  { value: 'cs.CL', label: 'cs.CL — Computation & Language (NLP)' },
  { value: 'cs.NE', label: 'cs.NE — Neural & Evolutionary Computing' },
  { value: 'cs.RO', label: 'cs.RO — Robotics' },
  { value: 'cs.IR', label: 'cs.IR — Information Retrieval' },
  { value: 'cs.SE', label: 'cs.SE — Software Engineering' },
  { value: 'stat.ML', label: 'stat.ML — Statistics / Machine Learning' },
  { value: 'eess.IV', label: 'eess.IV — Image & Video Processing' },
  { value: 'q-bio.QM', label: 'q-bio.QM — Quantitative Biology' },
];

const currentYear = new Date().getFullYear();

export default function KeywordSearch({ disabled, onResult }: Props) {
  const [keywords, setKeywords] = useState('');
  const [maxResults, setMaxResults] = useState(20);
  const [loading, setLoading] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  // filters
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo]     = useState('');
  const [sortBy, setSortBy]     = useState('relevance');
  const [category, setCategory] = useState('');

  const activeFilterCount = [dateFrom, dateTo, sortBy !== 'relevance' ? '1' : '', category].filter(Boolean).length;

  const handleSearch = async () => {
    if (!keywords.trim()) return;
    setLoading(true);
    try {
      const params: Record<string, string> = {
        keywords,
        max_results: String(maxResults),
        sort_by: sortBy,
        category,
      };
      if (dateFrom) params.date_from = dateFrom;
      if (dateTo)   params.date_to   = dateTo;

      const res = await apiFormPost<SearchResult>('/search-keywords', params);
      onResult(res);
    } catch (err: any) {
      console.error('Search error:', err);
      onResult({ error: 'Could not connect to the server. Please check your connection and try again.' });
    } finally {
      setLoading(false);
    }
  };

  const labelStyle: React.CSSProperties = {
    display: 'block', fontSize: '.82rem', fontWeight: 500,
    color: 'var(--text-muted)', marginBottom: '.4rem',
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '.85rem' }}>
      {/* Search bar row */}
      <div className="search-bar-row">
        <input
          className="search-bar-input"
          placeholder="Search..."
          value={keywords}
          onChange={(e) => setKeywords(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
          disabled={disabled}
        />
        <button className="search-bar-btn" onClick={handleSearch} disabled={disabled || loading || !keywords.trim()}>
          {loading ? <span className="spinner" /> : (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
            </svg>
          )}
        </button>
      </div>

      {/* Filters + Results count row */}
      <div style={{ display: 'flex', gap: '.75rem', alignItems: 'center' }}>
        <div style={{ width: '88px' }}>
          <label style={labelStyle}>Results</label>
          <input
            className="input"
            type="number" min={1} max={100}
            value={maxResults}
            onChange={(e) => setMaxResults(Number(e.target.value))}
            disabled={disabled}
          />
        </div>
        <button
          className={`btn btn-secondary`}
          onClick={() => setShowFilters((v) => !v)}
          disabled={disabled}
          style={{ position: 'relative', whiteSpace: 'nowrap', marginTop: 'auto' }}
          title="Toggle filters"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ marginRight: activeFilterCount ? '4px' : 0 }}>
            <polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/>
          </svg>
          {activeFilterCount > 0 && (
            <span style={{
              position: 'absolute', top: '-6px', right: '-6px',
              background: 'var(--accent)', color: '#fff',
              borderRadius: '999px', fontSize: '.65rem', fontWeight: 700,
              width: 16, height: 16, display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>{activeFilterCount}</span>
          )}
          Filters
        </button>
      </div>

      {/* Collapsible filter panel */}
      {showFilters && (
        <div style={{
          display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))',
          gap: '.75rem', padding: '1rem',
          background: 'var(--surface-alt)', borderRadius: '10px',
          border: '1px solid var(--border)',
        }}>
          {/* Date from */}
          <div>
            <label style={labelStyle}>Year from</label>
            <input
              className="input" type="number"
              min={1990} max={currentYear}
              placeholder="e.g. 2020"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              disabled={disabled}
            />
          </div>
          {/* Date to */}
          <div>
            <label style={labelStyle}>Year to</label>
            <input
              className="input" type="number"
              min={1990} max={currentYear}
              placeholder={String(currentYear)}
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              disabled={disabled}
            />
          </div>
          {/* Sort by */}
          <div>
            <label style={labelStyle}>Sort by</label>
            <select
              className="input"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              disabled={disabled}
            >
              <option value="relevance">Relevance</option>
              <option value="date">Newest first</option>
            </select>
          </div>
          {/* Category */}
          <div style={{ gridColumn: 'span 2' }}>
            <label style={labelStyle}>Subject category</label>
            <select
              className="input"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              disabled={disabled}
            >
              {CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>{c.label}</option>
              ))}
            </select>
          </div>
          {/* Clear filters */}
          {activeFilterCount > 0 && (
            <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
              <button
                className="btn btn-ghost"
                style={{ fontSize: '.8rem' }}
                onClick={() => { setDateFrom(''); setDateTo(''); setSortBy('relevance'); setCategory(''); }}
              >
                Clear filters
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
