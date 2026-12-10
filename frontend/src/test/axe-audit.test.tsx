import { render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import axe from 'axe-core';
import { AuthProvider } from '../contexts/AuthContext';
import { LoginPage } from '../pages/LoginPage';
import { AlertsPage } from '../pages/AlertsPage';
import { ReportsPage } from '../pages/ReportsPage';
import { SettingsPage } from '../pages/SettingsPage';
import { PredictionsPage } from '../pages/PredictionsPage';
import { DashboardPage } from '../pages/DashboardPage';
import { RedistributionPage } from '../pages/RedistributionPage';
import { TransfersPage } from '../pages/TransfersPage';
import { ProcurementPage } from '../pages/ProcurementPage';
import { ExpiryPage } from '../pages/ExpiryPage';
import { SimulationPage } from '../pages/SimulationPage';
import { AssistantPage } from '../pages/AssistantPage';
import { FacilitiesPage } from '../pages/FacilitiesPage';
import { MedicinesPage } from '../pages/MedicinesPage';
import { InventoryPage } from '../pages/InventoryPage';
import { UsersPage } from '../pages/UsersPage';
import { api } from '../services/api';
import { makeUser, mockApiResponse } from './factories';

// jsdom has no canvas implementation; axe measures icon ligatures via
// measureText, so stub the narrow surface axe touches (no stderr noise).
HTMLCanvasElement.prototype.getContext = (() => ({
  measureText: () => ({ width: 0 }),
})) as unknown as typeof HTMLCanvasElement.prototype.getContext;

async function expectNoSeriousViolations(container: HTMLElement) {
  // Let in-flight page queries settle first (avoids act() warnings from
  // state updates landing while axe runs).
  await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument());
  // color-contrast needs canvas rendering, which jsdom does not implement;
  // palette contrast is asserted separately in contrast.test.ts.
  const results = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false } },
  });
  const serious = results.violations.filter(
    (v) => v.impact === 'serious' || v.impact === 'critical',
  );
  expect(serious).toEqual([]);
}

function mockMeAndEmptyLists() {
  vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
    if (url.includes('/api/auth/me')) return mockApiResponse(makeUser());
    if (url.includes('/api/dashboard/summary')) {
      return mockApiResponse({
        total_facilities: 12,
        total_medicines: 32,
        total_inventory_units: 1000,
        critical_stockout_risks: 1,
        approaching_expiry_batches: 2,
        facilities_with_surplus: 3,
        pending_redistribution_proposals: 0,
        pending_procurement_recommendations: 1,
        estimated_shortages_preventable: 4,
        expiry_breakdown: { Expired: 1, Critical: 1 },
      });
    }
    if (url.includes('/api/dashboard/activity')) {
      return mockApiResponse({ recent_alerts: [], recent_audit_logs: [] });
    }
    if (url.includes('/api/expiry/overview')) {
      return mockApiResponse({ counts: {}, units: {}, total_batches: 0, at_risk_batches: [] });
    }
    if (url.includes('/api/reports/summary')) {
      return mockApiResponse({
        risk_counts: { Critical: 1, Low: 4 },
        expiry_counts: { Safe: 3 },
        expiry_units: { Safe: 120 },
        transfers_completed: 2,
        transfers_pending: 1,
        procurement_recommendations_count: 3,
        estimated_total_procurement_cost: 5000,
      });
    }
    return mockApiResponse([]);
  });
}

describe('axe-core audit (no serious/critical violations)', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
    mockMeAndEmptyLists();
  });

  afterEach(() => {
    window.localStorage.clear();
  });

  it('LoginPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await screen.findByRole('button', { name: /sign in/i });
    await expectNoSeriousViolations(container);
  });

  it('AlertsPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <AlertsPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Alerts & Audit Trail')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('ReportsPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <ReportsPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Analytics & Reports')).toBeInTheDocument());
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /export predictions csv/i })).toBeEnabled(),
    );
    await expectNoSeriousViolations(container);
  });

  it('SettingsPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser({ role: 'System Administrator' })}>
          <SettingsPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('System Settings')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('PredictionsPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <PredictionsPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /run stockout analysis/i })).toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(screen.getByText(/no predictions match your filter/i)).toBeInTheDocument(),
    );
    await expectNoSeriousViolations(container);
  });

  it('DashboardPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <DashboardPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Central Command Dashboard')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('RedistributionPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <RedistributionPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Smart Resource Redistribution Engine')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('TransfersPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <TransfersPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Transfer Management')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('ProcurementPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <ProcurementPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Intelligent Procurement Planning')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('ExpiryPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <ExpiryPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText(/Batch & Expiry Intelligence/)).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('SimulationPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <SimulationPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByRole('heading', { name: /Interactive What-If Simulation/ })).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('AssistantPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <AssistantPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByLabelText(/Ask the decision assistant/i)).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('FacilitiesPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <FacilitiesPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText(/Facilities/)).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('MedicinesPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <MedicinesPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByRole('heading', { name: /Medicine Catalogue/ })).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('InventoryPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser()}>
          <InventoryPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Network Inventory')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('UsersPage has no serious or critical violations', async () => {
    const { container } = render(
      <MemoryRouter>
        <AuthProvider initialUser={makeUser({ role: 'System Administrator' })}>
          <UsersPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('User & Role Management')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });
});
