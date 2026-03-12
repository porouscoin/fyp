'use client';

import DashboardLayout from '@/components/DashboardLayout';
import TrendsTab from '@/components/TrendsTab';

export default function TrendsPapersPage() {
  return (
    <DashboardLayout>
      <TrendsTab view="momentum" />
    </DashboardLayout>
  );
}
