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
import { api } from '../services/api';
import { makeUser, mockApiResponse, setSessionUser } from './factories';

// jsdom has no canvas implementation; axe measures icon ligatures via
// measureText, so stub the narrow surface axe touches (no stderr noise).
HTMLCanvasElement.prototype.getContext = (() => ({
  measureText: () => ({ width: 0 }),
})) as unknown as typeof HTMLCanvasElement.prototype.getContext;

async function expectNoSeriousViolations(container: HTMLElement) {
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
    setSessionUser();
    const { container } = render(
      <MemoryRouter>
        <AuthProvider>
          <AlertsPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Alerts & Audit Trail')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('ReportsPage has no serious or critical violations', async () => {
    setSessionUser();
    const { container } = render(
      <MemoryRouter>
        <AuthProvider>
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
    setSessionUser(makeUser({ role: 'System Administrator' }));
    const { container } = render(
      <MemoryRouter>
        <AuthProvider>
          <SettingsPage />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('System Settings')).toBeInTheDocument());
    await expectNoSeriousViolations(container);
  });

  it('PredictionsPage has no serious or critical violations', async () => {
    setSessionUser();
    const { container } = render(
      <MemoryRouter>
        <AuthProvider>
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
});
