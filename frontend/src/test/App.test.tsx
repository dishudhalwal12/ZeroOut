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
  it('renders login page with demo role quick-fill buttons', () => {
    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText('ZeroOut')).toBeInTheDocument();
    expect(screen.getByText('Network Admin')).toBeInTheDocument();
    expect(screen.getByText('Facility A Manager')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Network Admin'));
    const emailInput = screen.getByLabelText(/email address/i) as HTMLInputElement;
    expect(emailInput.value).toBe('network@zeroout.ai');
  });

  it('displays API error banner when login fails', async () => {
    vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Invalid email or password'));
    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.click(screen.getByText('Network Admin'));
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
        full_name: 'Priya Nair',
        email: 'network@zeroout.ai',
        role: 'Network Administrator',
        facility_id: null,
        is_active: true,
      })
    );
    window.localStorage.setItem('zeroout_token', 'test-token');

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/predictions']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByRole('button', { name: /go back/i })).toBeInTheDocument();
    expect(screen.getByText('Central Dashboard')).toBeInTheDocument();
    expect(screen.getByText('What-If Simulation')).toBeInTheDocument();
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
        full_name: 'Priya Nair',
        email: 'network@zeroout.ai',
        role: 'Network Administrator',
        facility_id: null,
        is_active: true,
      })
    );
    window.localStorage.setItem('zeroout_token', 'test-token');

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
        return { data: [{ id: 1, supplier_name: 'Bharat BioPharma', average_lead_time_days: 5 }] };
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
