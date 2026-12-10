import { mockApiResponse } from './factories';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../contexts/AuthContext';
import { AccessibleChart, Badge, Button, ConfirmDialog } from '../components/UI';
import { App } from '../App';
import { DashboardLayout } from '../layouts/DashboardLayout';
import { AlertsPage } from '../pages/AlertsPage';
import { AssistantPage } from '../pages/AssistantPage';
import { DashboardPage } from '../pages/DashboardPage';
import { ExpiryPage } from '../pages/ExpiryPage';
import { FacilitiesPage } from '../pages/FacilitiesPage';
import { InventoryPage } from '../pages/InventoryPage';
import { LoginPage } from '../pages/LoginPage';
import { MedicinesPage } from '../pages/MedicinesPage';
import { PredictionsPage } from '../pages/PredictionsPage';
import { ProcurementPage } from '../pages/ProcurementPage';
import { RedistributionPage } from '../pages/RedistributionPage';
import { ReportsPage } from '../pages/ReportsPage';
import { SettingsPage } from '../pages/SettingsPage';
import { SimulationPage } from '../pages/SimulationPage';
import { TransfersPage } from '../pages/TransfersPage';
import { UsersPage } from '../pages/UsersPage';
import { api } from '../services/api';

function setSession() {
  window.localStorage.setItem(
    'zeroout_user',
    JSON.stringify({
      id: 2,
      full_name: 'Network Command Lead',
      email: 'network@zeroout.ai',
      role: 'Network Administrator',
      facility_id: null,
      is_active: true,
    })
  );
}

async function renderPage(page: React.ReactElement) {
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      <AuthProvider>
        <MemoryRouter>{page}</MemoryRouter>
      </AuthProvider>
    );
  });
  return utils;
}

describe('ConfirmDialog busy guard', () => {
  it('ignores Escape, backdrop click and Tab-trap dismissal while busy', () => {
    const onCancel = vi.fn();
    const utils = render(
      <ConfirmDialog
        open
        title="Delete lift item"
        message="This cannot be undone."
        busy
        onConfirm={vi.fn()}
        onCancel={onCancel}
      />
    );
    const dialog = screen.getByRole('dialog');
    expect(screen.getByRole('button', { name: /cancel/i })).toBeDisabled();
    expect(screen.getByRole('button', { name: /working/i })).toBeDisabled();

    fireEvent.keyDown(document, { key: 'Escape' });
    fireEvent.mouseDown(dialog.parentElement as HTMLElement);
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(onCancel).not.toHaveBeenCalled();

    utils.rerender(
      <ConfirmDialog
        open
        title="Delete lift item"
        message="This cannot be undone."
        onConfirm={vi.fn()}
        onCancel={onCancel}
      />
    );
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onCancel).toHaveBeenCalledTimes(1);
    fireEvent.mouseDown(dialog.parentElement as HTMLElement);
    expect(onCancel).toHaveBeenCalledTimes(2);
  });
});

describe('WCAG 2.2 target size (SC 2.5.8)', () => {
  it('small Button carries explicit 32px minimum target sizing', () => {
    render(<Button size="sm">Small action</Button>);
    const btn = screen.getByRole('button', { name: /small action/i });
    expect(btn.className).toContain('min-h-[32px]');
    expect(btn.className).toContain('min-w-[32px]');
  });
});

describe('LoginPage landmark and successful sign-in', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('exposes a skip link and main landmark containing the form', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: false, demo_enabled: true, demo_roles: ['network_admin', 'system_admin', 'facility_manager', 'procurement_officer'], user: null }));
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({
        access_token: 'tok-lift',
        user: {
          id: 2,
          full_name: 'Network Command Lead',
          email: 'network@zeroout.ai',
          role: 'Network Administrator',
          facility_id: null,
          is_active: true,
        },
      }));
    await renderPage(<LoginPage />);

    const skipLink = screen.getByRole('link', { name: /skip to main content/i });
    expect(skipLink).toHaveAttribute('href', '#main-content');
    const main = screen.getByRole('main');
    expect(main).toHaveAttribute('id', 'main-content');
    expect(main.contains(screen.getByRole('button', { name: /sign in/i }))).toBe(true);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'network@zeroout.ai' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'TestPassword!26' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    await waitFor(() => {
      expect(JSON.parse(window.localStorage.getItem('zeroout_user') ?? '{}').email).toBe('network@zeroout.ai');
    });
  });
});

describe('ReportsPage export and failure branches', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  const summaryData = {
    risk_counts: { Critical: 3, Low: 20 },
    expiry_counts: { Critical: 2, Safe: 10 },
    expiry_units: { Critical: 20, Safe: 300 },
    transfers_completed: 2,
    transfers_pending: 1,
    procurement_recommendations_count: 5,
    estimated_total_procurement_cost: 12000,
  };

  it('downloads the CSV export through a blob anchor click', async () => {
    const createObjectURL = vi.fn(() => 'blob:zeroout-report');
    Object.assign(window.URL, { createObjectURL });
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/reports/export')) return { data: 'Facility,Medicine\nFacility A,Medicine X' };
      return { data: summaryData };
    });

    await renderPage(<ReportsPage />);
    await waitFor(() => expect(screen.getByRole('button', { name: /export predictions csv/i })).toBeEnabled());

    fireEvent.click(screen.getByRole('button', { name: /export predictions csv/i }));
    await waitFor(() => expect(createObjectURL).toHaveBeenCalled());
    expect(anchorClick).toHaveBeenCalled();
  });

  it('shows an error banner when the CSV export fails', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/reports/export')) throw new Error('Export exploded');
      return { data: summaryData };
    });

    await renderPage(<ReportsPage />);
    await waitFor(() => expect(screen.getByRole('button', { name: /export predictions csv/i })).toBeEnabled());

    fireEvent.click(screen.getByRole('button', { name: /export predictions csv/i }));
    await waitFor(() => expect(screen.getByText(/export exploded/i)).toBeInTheDocument());
  });

  it('renders heading and error when the summary fetch fails', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('Summary unavailable'));
    await renderPage(<ReportsPage />);
    await waitFor(() => expect(screen.getByText(/summary unavailable/i)).toBeInTheDocument());
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Analytics & Reports');
    expect(screen.queryByRole('img', { name: /stockout risk breakdown/i })).not.toBeInTheDocument();
  });
});

describe('SimulationPage overrides, reset and error branches', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  const simResult = {
    facility_name: 'Facility B',
    medicine_name: 'Medicine Y',
    summary: 'Simulated demand drops coverage below safety stock.',
    delta_days_of_stock: -1.2,
    delta_procurement_qty: 10,
    original: {
      usable_stock: 16,
      daily_demand: 3,
      days_of_stock: 5.33,
      predicted_stockout_date: null,
      risk_level: 'High',
      reorder_point: 33,
      recommended_procurement_qty: 20,
      redistribution_possible: true,
      suggested_transfer_qty: 4,
      suggested_donor_facility: 'Facility B - Central Logistics Hub',
      expiring_within_30d_qty: 0,
    },
    simulated: {
      usable_stock: 16,
      daily_demand: 2.1,
      days_of_stock: 7.62,
      predicted_stockout_date: '2026-12-20',
      risk_level: 'Medium',
      reorder_point: 28,
      recommended_procurement_qty: 10,
      redistribution_possible: false,
      suggested_transfer_qty: 0,
      suggested_donor_facility: null,
      expiring_within_30d_qty: 0,
    },
  };

  function mockLists() {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/facilities')) {
        return {
          data: [
            { id: 1, facility_name: 'Facility A' },
            { id: 2, facility_name: 'Facility B' },
          ],
        };
      }
      return {
        data: [
          { id: 1, medicine_name: 'Medicine X' },
          { id: 2, medicine_name: 'Medicine Y' },
        ],
      };
    });
  }

  it('runs with every override, renders both donor branches, then resets', async () => {
    mockLists();
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse(simResult));
    await renderPage(<SimulationPage />);
    await waitFor(() => expect(screen.getByText('Facility B')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Select facility for simulation'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Select medicine for simulation'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Current inventory override'), { target: { value: '-30' } });
    fireEvent.change(screen.getByPlaceholderText('Use live DB stock'), { target: { value: '16' } });
    fireEvent.change(screen.getByPlaceholderText('Use avg supplier lead time'), { target: { value: '9' } });
    fireEvent.change(screen.getByPlaceholderText('Use medicine safety stock'), { target: { value: '15' } });
    fireEvent.change(screen.getByLabelText('Safety stock override'), { target: { value: '10' } });

    fireEvent.click(screen.getByRole('button', { name: /run what-if simulation/i }));
    await waitFor(() => expect(screen.getByText(/simulated demand drops coverage/i)).toBeInTheDocument());

    expect(postSpy).toHaveBeenCalledWith(
      '/api/simulation/run',
      expect.objectContaining({
        facility_id: 2,
        medicine_id: 2,
        current_inventory_override: 16,
        lead_time_days_override: 9,
        safety_stock_override: 15,
        expiry_days_shift: 10,
        demand_multiplier_pct: -30,
      })
    );
    expect(screen.getByText(/redistribution available: \+4 units/i)).toBeInTheDocument();
    expect(screen.getByText(/no eligible donor surplus/i)).toBeInTheDocument();
    expect(screen.getAllByText(/none \(180d\+\)/i).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('button', { name: /reset scenario/i }));
    await waitFor(() => {
      expect(screen.queryByText(/simulated demand drops coverage/i)).not.toBeInTheDocument();
    });
  });

  it('shows an error banner when the simulation request fails', async () => {
    mockLists();
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Simulation exploded'));
    await renderPage(<SimulationPage />);
    await waitFor(() => expect(screen.getByText('Facility B')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /run what-if simulation/i }));
    await waitFor(() => expect(screen.getByText(/simulation exploded/i)).toBeInTheDocument());
  });
});

describe('DashboardPage rich data, filters and failure branches', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  function mockRichDashboard() {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/dashboard/summary')) {
        return {
          data: {
            total_facilities: 12,
            total_medicines: 32,
            total_inventory_units: 39945,
            critical_stockout_risks: 15,
            approaching_expiry_batches: 10,
            facilities_with_surplus: 6,
            pending_redistribution_proposals: 8,
            pending_procurement_recommendations: 3,
            estimated_shortages_preventable: 8,
            expiry_breakdown: { Expired: 2, Critical: 1, 'Approaching Expiry': 7, Safe: 100 },
            predictions_warmup_status: 'completed',
          },
        };
      }
      if (url.includes('/dashboard/risk-distribution')) {
        return { data: [{ risk_level: 'Critical', count: 3 }, { risk_level: 'MysteryLevel', count: 1 }] };
      }
      if (url.includes('/dashboard/consumption-trends')) {
        return { data: [{ date: '2026-12-01', quantity_consumed: 120 }] };
      }
      if (url.includes('/dashboard/facility-comparison')) {
        return { data: [{ facility_code: 'FAC-A', total_units: 500 }] };
      }
      if (url.includes('/dashboard/activity')) {
        return {
          data: {
            recent_alerts: [
              { id: 7, title: 'Critical stockout warning', message: 'Medicine X runs out soon', severity: 'critical' },
            ],
            recent_audit_logs: [
              { id: 9, action: 'USER_LOGIN', description: 'network@zeroout.ai logged in', timestamp: '2026-12-09T08:00:00Z' },
            ],
          },
        };
      }
      if (url.includes('/api/facilities')) {
        return { data: [{ id: 1, facility_name: 'Facility A - Apex Metro Medical Center' }] };
      }
      return { data: [] };
    });
  }

  it('renders alerts/audit rows and applies facility and window filters', async () => {
    mockRichDashboard();
    await renderPage(<DashboardPage />);

    await waitFor(() => expect(screen.getByText('Critical stockout warning')).toBeInTheDocument());
    expect(screen.getByText('Medicine X runs out soon')).toBeInTheDocument();
    expect(screen.getByText('USER_LOGIN')).toBeInTheDocument();
    expect(screen.getByText(/network@zeroout\.ai logged in/)).toBeInTheDocument();
    expect(screen.getAllByText(/MysteryLevel/).length).toBeGreaterThan(0);

    fireEvent.change(screen.getByLabelText('Filter by facility'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Consumption trend window'), { target: { value: '90' } });
    await waitFor(() => expect(screen.getByText(/Network Consumption Trend \(90 Days\)/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /run stockout predictions/i }));
    fireEvent.click(screen.getByRole('button', { name: /optimize redistribution/i }));
    fireEvent.click(screen.getByRole('button', { name: /procurement plan/i }));
    fireEvent.click(screen.getByRole('button', { name: /what-if simulator/i }));
    fireEvent.click(screen.getByRole('button', { name: /view all/i }));
    fireEvent.click(screen.getByRole('button', { name: /^refresh$/i }));
    await waitFor(() => expect(screen.getByText('Critical stockout warning')).toBeInTheDocument());
  });

  it('renders heading and error when dashboard loads fail', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('Dashboard unavailable'));
    await renderPage(<DashboardPage />);
    await waitFor(() => expect(screen.getByText(/dashboard unavailable/i)).toBeInTheDocument());
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Central Command Dashboard');
    fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
    await waitFor(() => expect(screen.queryByText(/dashboard unavailable/i)).not.toBeInTheDocument());
  });
});

describe('DashboardLayout navigation interactions', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('exercises open/close/backdrop/nav-link and sign-out handlers', async () => {
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ detail: 'Logged out' }));
    await renderPage(<DashboardLayout />);

    fireEvent.click(screen.getByRole('button', { name: /open navigation/i }));
    fireEvent.click(screen.getByRole('button', { name: /close navigation overlay/i }));
    fireEvent.click(screen.getByRole('button', { name: /open navigation/i }));
    fireEvent.click(screen.getByRole('button', { name: /^close navigation$/i }));
    fireEvent.click(screen.getByRole('link', { name: /stockout forecast/i }));
    fireEvent.click(screen.getByRole('button', { name: /sign out/i }));

    await waitFor(() => expect(window.localStorage.getItem('zeroout_user')).toBeNull());
  });
});

describe('Error banner dismiss callbacks across pages', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('dismisses load-failure banners on every data page', async () => {
    const pages: Array<[string, React.ReactElement]> = [
      ['Alerts', <AlertsPage />],
      ['Expiry', <ExpiryPage />],
      ['Facilities', <FacilitiesPage />],
      ['Inventory', <InventoryPage />],
      ['Medicines', <MedicinesPage />],
      ['Predictions', <PredictionsPage />],
      ['Procurement', <ProcurementPage />],
      ['Redistribution', <RedistributionPage />],
      ['Transfers', <TransfersPage />],
      ['Users', <UsersPage />],
    ];
    for (const [name, page] of pages) {
      vi.spyOn(api, 'get').mockRejectedValue(new Error(`${name} load failed`));
      const utils = await renderPage(page);
      await waitFor(() => expect(screen.getByText(new RegExp(`${name} load failed`, 'i'))).toBeInTheDocument());
      fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
      await waitFor(() =>
        expect(screen.queryByText(new RegExp(`${name} load failed`, 'i'))).not.toBeInTheDocument()
      );
      utils.unmount();
      vi.restoreAllMocks();
      setSession();
    }
  });

  it('dismisses the login failure banner', async () => {
    window.localStorage.clear();
    vi.spyOn(api, 'get').mockRejectedValue(new Error('401'));
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Invalid email or password'));
    await renderPage(<LoginPage />);
    fireEvent.change(screen.getByLabelText(/email address/i), { target: { value: 'a@b.co' } });
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: 'secret123' } });
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));
    await waitFor(() => expect(screen.getByText(/invalid email or password/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
    await waitFor(() => expect(screen.queryByText(/invalid email or password/i)).not.toBeInTheDocument());
  });

  it('dismisses the settings reset failure banner', async () => {
    window.localStorage.setItem(
      'zeroout_user',
      JSON.stringify({
        id: 1,
        full_name: 'Sys Admin',
        email: 'sysadmin@zeroout.ai',
        role: 'System Administrator',
        facility_id: null,
        is_active: true,
      })
    );
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Reset exploded'));
    await renderPage(<SettingsPage />);
    fireEvent.click(screen.getByRole('button', { name: /reset simulated demo data/i }));
    fireEvent.click(screen.getByRole('button', { name: /reset demo data|confirm/i }));
    await waitFor(() => expect(screen.getByText(/reset exploded/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
    await waitFor(() => expect(screen.queryByText(/reset exploded/i)).not.toBeInTheDocument());
  });
});

describe('AssistantPage form submit and error dismiss', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('submits a typed question through the form', async () => {
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ answer: 'Typed answer about Medicine X.', provider: 'Deterministic', supporting_data: {}, disclaimer: 'Simulated.' }));
    await renderPage(<AssistantPage />);
    fireEvent.change(screen.getByLabelText('Ask the decision assistant'), {
      target: { value: 'Why is Medicine X at risk?' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^ask$/i }));
    await waitFor(() => expect(screen.getByText(/typed answer about medicine x/i)).toBeInTheDocument());
  });

  it('dismisses the assistant failure banner', async () => {
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Assistant exploded'));
    await renderPage(<AssistantPage />);
    fireEvent.change(screen.getByLabelText('Ask the decision assistant'), {
      target: { value: 'Why is Medicine X at risk?' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^ask$/i }));
    await waitFor(() => expect(screen.getByText(/assistant exploded/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
    await waitFor(() => expect(screen.queryByText(/assistant exploded/i)).not.toBeInTheDocument());
  });
});


describe('AccessibleChart data-table disclosure & badge icons', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('toggles a visible keyboard-focusable data table from the chart card', async () => {
    render(
      <AccessibleChart
        label="Stockout risk distribution by risk level"
        summary={[
          { label: 'Critical', value: 3 },
          { label: 'Low', value: 7 },
        ]}
      >
        <div>chart</div>
      </AccessibleChart>
    );
    const toggle = screen.getByRole('button', { name: /view data table/i });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getAllByText('Critical').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('3').length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('button', { name: /hide data table/i }));
    expect(screen.getByRole('button', { name: /view data table/i })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
  });

  it('pairs risk/expiry badges with aria-hidden semantic icons (never color-only)', () => {
    const { container } = render(
      <div>
        <Badge variant="critical">Critical</Badge>
        <Badge variant="high">High</Badge>
        <Badge variant="medium">Medium</Badge>
        <Badge variant="low">Low</Badge>
      </div>
    );
    expect(screen.getByText('Critical')).toBeInTheDocument();
    const icons = container.querySelectorAll('svg[aria-hidden="true"]');
    expect(icons.length).toBeGreaterThanOrEqual(4);
  });

  it('gates the app behind the forced password change until it succeeds', async () => {
    window.localStorage.setItem(
      'zeroout_user',
      JSON.stringify({
        id: 9,
        full_name: 'Gated User',
        email: 'gated@zeroout.ai',
        role: 'Facility Manager',
        facility_id: 1,
        is_active: true,
        must_change_password: true,
      })
    );
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/dashboard/summary')) {
        return mockApiResponse({
          total_facilities: 12,
          total_medicines: 32,
          total_inventory_units: 100,
          critical_stockout_risks: 1,
          approaching_expiry_batches: 0,
          facilities_with_surplus: 1,
          pending_redistribution_proposals: 0,
          pending_procurement_recommendations: 0,
          transfers_completed: 0,
          estimated_shortages_preventable: 0,
          expiry_breakdown: { Safe: 1 },
          predictions_warmup_status: 'completed',
        });
      }
      if (url.includes('/api/dashboard/activity')) {
        return mockApiResponse({ recent_alerts: [], recent_audit_logs: [] });
      }
      return mockApiResponse([]);
    });
    const postSpy = vi.spyOn(api, 'post').mockImplementation(async (url: string) => {
      if (url.includes('/api/auth/change-password')) {
        return mockApiResponse({
          id: 9,
          full_name: 'Gated User',
          email: 'gated@zeroout.ai',
          role: 'Facility Manager',
          facility_id: 1,
          is_active: true,
          must_change_password: false,
        });
      }
      return mockApiResponse({});
    });
    window.history.pushState({}, '', '/');
    render(<App />);

    expect(await screen.findByText('Change your password')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/current password/i), {
      target: { value: 'InitialPass!26' },
    });
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: 'BrandNewPass!26' },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: 'BrandNewPass!26' },
    });
    fireEvent.click(screen.getByRole('button', { name: /update password/i }));

    await waitFor(() =>
      expect(postSpy).toHaveBeenCalledWith('/api/auth/change-password', {
        current_password: 'InitialPass!26',
        new_password: 'BrandNewPass!26',
      })
    );
    await waitFor(() =>
      expect(screen.queryByText('Change your password')).not.toBeInTheDocument()
    );
  });
});
