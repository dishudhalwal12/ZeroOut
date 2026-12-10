import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { DashboardLayout } from '../layouts/DashboardLayout';
import { AssistantPage } from '../pages/AssistantPage';
import { DashboardPage } from '../pages/DashboardPage';
import { LoginPage } from '../pages/LoginPage';
import { ProcurementPage } from '../pages/ProcurementPage';
import { RedistributionPage } from '../pages/RedistributionPage';
import { SimulationPage } from '../pages/SimulationPage';
import { TransfersPage } from '../pages/TransfersPage';
import { Badge, ConfirmDialog, ErrorBanner, StatCard } from '../components/UI';
import { api } from '../services/api';

describe('ZeroOut Frontend', () => {
  it('renders production-scoped demo role buttons when demo mode is enabled', async () => {
    // Production session shape: only the non-privileged demo roles are
    // offered (ALLOW_PUBLIC_DEMO_LOGIN=true); admin buttons stay hidden.
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(api, 'get').mockResolvedValue({
      data: {
        authenticated: false,
        user: null,
        demo_enabled: true,
        demo_roles: ['facility_manager', 'procurement_officer'],
      },
    });
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue({
      data: {
        user: {
          id: 2,
          full_name: 'Network Command Lead',
          email: 'network@zeroout.ai',
          role: 'Network Administrator',
          facility_id: null,
          is_active: true,
        },
      },
    });
    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText('ZeroOut')).toBeInTheDocument();
    expect(await screen.findByText('Facility A Manager')).toBeInTheDocument();
    expect(screen.getByText('Procurement Officer')).toBeInTheDocument();
    expect(screen.queryByText('Network Admin')).not.toBeInTheDocument();
    expect(screen.queryByText('System Admin')).not.toBeInTheDocument();
    expect(
      screen.getByText(/Privileged admin roles require credentialed login in production/),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByText('Facility A Manager'));
    await waitFor(() =>
      expect(postSpy).toHaveBeenCalledWith('/api/auth/demo-login', { role: 'facility_manager' }),
    );
  });

  it('displays API error banner when login fails', async () => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(api, 'get').mockResolvedValue({
      data: { authenticated: false, user: null, demo_enabled: false },
    });
    vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Invalid email or password'));
    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'network@zeroout.ai' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'TestPassword!26' },
    });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByText(/invalid email or password/i)).toBeInTheDocument();
    });
  });

  it('renders StatCard, Badge, ErrorBanner, and ConfirmDialog accurately', () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <div>
        <StatCard title="Critical Risks" value={4} icon={<span>!</span>} accent="red" />
        <Badge variant="critical">Critical</Badge>
        <ErrorBanner message="Network timeout" />
        <ConfirmDialog
          open={true}
          title="Confirm Action"
          message="Proceed with transfer?"
          onConfirm={onConfirm}
          onCancel={onCancel}
        />
      </div>
    );
    expect(screen.getByText('Critical Risks')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
    expect(screen.getByText('Network timeout')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('renders DashboardLayout with Back button and sidebar navigation', () => {
    window.localStorage.setItem(
      'zeroout_user',
      JSON.stringify({
        id: 1,
        full_name: 'Network Command Lead',
        email: 'network@zeroout.ai',
        role: 'Network Administrator',
        facility_id: null,
        is_active: true,
      })
    );

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/predictions']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByRole('button', { name: /go back/i })).toBeInTheDocument();
    expect(screen.getByText('Overview')).toBeInTheDocument();
    expect(screen.getByText('Scenario Lab')).toBeInTheDocument();
    window.localStorage.clear();
  });

  it('renders AssistantPage and displays grounded response on quick-prompt click', async () => {
    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        answer: 'Facility A is at Critical risk for Medicine X.',
        provider: 'Deterministic Supply-Chain Engine',
        supporting_data: {},
        disclaimer: 'Decision-support only.',
      },
    });

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>
    );

    const promptBtn = screen.getByText('Which medicines may run out in the next seven days?');
    fireEvent.click(promptBtn);

    await waitFor(() => {
      expect(screen.getByText(/Facility A is at Critical risk/i)).toBeInTheDocument();
    });
  });

  it('renders SimulationPage and runs a +30% what-if scenario', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/facilities')) {
        return { data: [{ id: 1, facility_name: 'Facility A' }] };
      }
      return { data: [{ id: 1, medicine_name: 'Medicine X' }] };
    });
    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        facility_name: 'Facility A',
        medicine_name: 'Medicine X',
        original: {
          usable_stock: 5,
          daily_demand: 2.0,
          days_of_stock: 2.5,
          predicted_stockout_date: '2026-12-08',
          risk_level: 'Critical',
          reorder_point: 24,
          recommended_procurement_qty: 65,
          redistribution_possible: true,
          suggested_transfer_qty: 33,
          suggested_donor_facility: 'Facility B',
          expiring_within_30d_qty: 0,
        },
        simulated: {
          usable_stock: 5,
          daily_demand: 2.6,
          days_of_stock: 1.9,
          predicted_stockout_date: '2026-12-07',
          risk_level: 'Critical',
          reorder_point: 28,
          recommended_procurement_qty: 83,
          redistribution_possible: true,
          suggested_transfer_qty: 41,
          suggested_donor_facility: 'Facility B',
          expiring_within_30d_qty: 0,
        },
        delta_days_of_stock: -0.6,
        delta_procurement_qty: 18,
        summary: 'Simulated scenario changes Days of Stock from 2.5d to 1.9d.',
      },
    });

    render(
      <MemoryRouter>
        <SimulationPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Facility A')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: /run what-if simulation/i }));
    await waitFor(() => {
      expect(screen.getByText(/Simulated scenario changes Days of Stock/i)).toBeInTheDocument();
    });
  });

  it('renders TransfersPage and ProcurementPage with mocked API data', async () => {
    window.localStorage.setItem(
      'zeroout_user',
      JSON.stringify({
        id: 1,
        full_name: 'Network Command Lead',
        email: 'network@zeroout.ai',
        role: 'Network Administrator',
        facility_id: null,
        is_active: true,
      })
    );

    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/transfers')) {
        return {
          data: [
            {
              id: 1,
              source_facility_name: 'Facility B',
              destination_facility_name: 'Facility A',
              medicine_name: 'Medicine X',
              batch_number: 'MED-X-FAC-B-B01',
              quantity: 25,
              transportation_time_days: 0.5,
              status: 'proposed',
              created_at: '2026-12-05T00:00:00Z',
            },
          ],
        };
      }
      if (url.includes('/api/procurement/recommendations')) {
        return { data: [] };
      }
      if (url.includes('/api/purchase-orders')) {
        return { data: [] };
      }
      if (url.includes('/api/suppliers')) {
        return { data: [{ id: 1, supplier_name: 'MedCore National Supply', average_lead_time_days: 5 }] };
      }
      return { data: [] };
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <TransfersPage />
          <ProcurementPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/MED-X-FAC-B-B01/)).toBeInTheDocument();
      expect(screen.getByText('Intelligent Procurement Planning')).toBeInTheDocument();
    });
    window.localStorage.clear();
  });

  it('renders DashboardPage KPIs and background warmup banner', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/dashboard/summary')) {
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
            predictions_warmup_status: 'running',
          },
        };
      }
      if (url.includes('/api/dashboard/activity')) {
        return { data: { recent_alerts: [], recent_audit_logs: [] } };
      }
      return { data: [] };
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Central Command Dashboard')).toBeInTheDocument();
      expect(screen.getByText(/Initial ML demand forecasting is warming up/i)).toBeInTheDocument();
    });
  });

  it('renders RedistributionPage with unmatched critical shortages fallback', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/redistribution/recommendations')) {
        return { data: [] };
      }
      if (url.includes('/api/predictions')) {
        return {
          data: [
            {
              id: 2,
              facility_id: 1,
              facility_name: 'Facility A',
              medicine_id: 2,
              medicine_name: 'Medicine Y',
              days_of_stock: 1.3,
            },
          ],
        };
      }
      return { data: [] };
    });

    render(
      <MemoryRouter>
        <RedistributionPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Critical Shortages Without Safe Network Donor/i)).toBeInTheDocument();
      expect(screen.getByText('Medicine Y')).toBeInTheDocument();
    });
  });
});
