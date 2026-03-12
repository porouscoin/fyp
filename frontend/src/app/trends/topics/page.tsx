'use client';

import DashboardLayout from '@/components/DashboardLayout';
import TrendsTab from '@/components/TrendsTab';

export default function TrendsTopicsPage() {
  return (
    <DashboardLayout>
      <TrendsTab view="trends" />
    </DashboardLayout>
  );
}
