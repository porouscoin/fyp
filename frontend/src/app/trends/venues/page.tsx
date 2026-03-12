'use client';

import DashboardLayout from '@/components/DashboardLayout';
import TrendsTab from '@/components/TrendsTab';

export default function TrendsVenuesPage() {
  return (
    <DashboardLayout>
      <TrendsTab view="venues" />
    </DashboardLayout>
  );
}
