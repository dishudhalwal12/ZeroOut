import { mockApiResponse } from './factories';
import { renderPage, setNetworkSession } from './testUtils';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Button, ConfirmDialog } from '../components/UI';








import { LoginPage } from '../pages/LoginPage';




import { ReportsPage } from '../pages/ReportsPage';

import { SimulationPage } from '../pages/SimulationPage';


import { api } from '../services/api';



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

    // Successful sign-in navigates away from /login (in-memory session only;
    // nothing is persisted to Web Storage).
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /^sign in$/i })).not.toBeInTheDocument();
    });
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('associates inline validation errors with their inputs via aria attributes', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: false, demo_enabled: false, demo_roles: [], user: null }));
    await renderPage(<LoginPage />);
    // Native type=email validation intercepts malformed addresses before
    // zod runs, so drive the reachable field error (short password).
    fireEvent.change(screen.getByLabelText(/email address/i), { target: { value: 'user@example.com' } });
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));
    const passwordError = await screen.findByText(/at least 8 characters/i);
    expect(passwordError).toHaveAttribute('id', 'password-error');
    expect(passwordError).toHaveAttribute('role', 'alert');
    const passwordInput = screen.getByLabelText(/password/i);
    expect(passwordInput).toHaveAttribute('aria-invalid', 'true');
    expect(passwordInput).toHaveAttribute('aria-describedby', 'password-error');
    const emailInput = screen.getByLabelText(/email address/i);
    expect(emailInput).toHaveAttribute('aria-invalid', 'false');
    expect(emailInput).not.toHaveAttribute('aria-describedby');
  });
});

describe('ReportsPage export and failure branches', () => {
  beforeEach(() => {
    setNetworkSession();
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
    setNetworkSession();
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

