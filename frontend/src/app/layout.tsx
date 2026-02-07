import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'resembl – Research Paper Similarity Analysis',
  description: 'Find and analyze similar research papers using AI-powered embeddings',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
