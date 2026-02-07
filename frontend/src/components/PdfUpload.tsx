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
      onComplete({ error: err.message } as AnalysisResult);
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
      <h3 className="card-title">📤 Upload PDF</h3>
      <div
        className={`upload-area ${dragging ? 'dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={() => fileRef.current?.click()}
      >
        <input ref={fileRef} type="file" accept=".pdf" hidden onChange={handleSelect} disabled={disabled} />
        <p style={{ fontSize: '2rem', marginBottom: '.5rem' }}>📄</p>
        <p>{fileName || 'Drop a PDF here or click to browse'}</p>
        <p style={{ fontSize: '.8rem', color: 'var(--text-muted)', marginTop: '.5rem' }}>
          Supports .pdf files
        </p>
      </div>
    </div>
  );
}
