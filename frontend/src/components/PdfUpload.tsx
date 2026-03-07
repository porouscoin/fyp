'use client';

import { useState, useRef, useCallback } from 'react';
import { apiFormPost } from '@/lib/api';
import type { AnalysisResult } from '@/lib/types';

interface Props {
  disabled: boolean;
  onStart: (sessionId: string) => void;
  onComplete: (result: AnalysisResult) => void;
}

export default function PdfUpload({ disabled, onStart, onComplete }: Props) {
  const [dragging, setDragging] = useState(false);
  const [fileName, setFileName] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  const doUpload = useCallback(async (file: File) => {
    setFileName(file.name);
    const sid = `pdf_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`;
    onStart(sid);

    try {
      const res = await apiFormPost<AnalysisResult>('/analyze-pdf', {
        pdf_file: file,
        session_id: sid,
      });
      onComplete(res);
    } catch (err: any) {
      console.error('Upload error:', err);
      onComplete({ error: 'Could not connect to the server. Please check your connection and try again.' } as AnalysisResult);
    }
  }, [onStart, onComplete]);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file?.name.toLowerCase().endsWith('.pdf')) doUpload(file);
  };

  const handleSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) doUpload(file);
  };

  return (
    <div>
      <div
        className={`upload-area ${dragging ? 'dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={() => fileRef.current?.click()}
      >
        <input ref={fileRef} type="file" accept=".pdf" hidden onChange={handleSelect} disabled={disabled} />
        <div style={{ width: 48, height: 48, margin: '0 auto .75rem', background: 'var(--primary-light)', borderRadius: 'var(--radius-sm)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <svg width="24" height="24" fill="none" stroke="var(--primary)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
        </div>
        <p style={{ fontWeight: 500, marginBottom: '.25rem' }}>{fileName || 'Drop PDF here or click to browse'}</p>
        <p style={{ fontSize: '.8rem', color: 'var(--text-muted)' }}>
          Supports .pdf files up to 20MB
        </p>
      </div>
    </div>
  );
}
