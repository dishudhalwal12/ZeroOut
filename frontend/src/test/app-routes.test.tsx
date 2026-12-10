import { mockApiResponse } from './factories';
import { render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { App } from '../App';
import { api } from '../services/api';

function setSession() {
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
}

function mockDashboardApi() {
  vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
    if (url.includes('/api/dashboard/summary')) {
      return mockApiResponse({
          total_facilities: 12,
          total_medicines: 32,
          total_inventory_units: 39945,
          critical_stockout_risks: 15,
          approaching_expiry_batches: 10,
          facilities_with_surplus: 6,
          pending_redistribution_proposals: 8,
          pending_procurement_recommendations: 3,
          transfers_completed: 2,
          estimated_shortages_preventable: 8,
          expiry_breakdown: { Expired: 2, Critical: 1, 'Approaching Expiry': 7, Safe: 100 },
          predictions_warmup_status: 'completed',
        });
    }
    if (url.includes('/api/dashboard/activity')) {
      return mockApiResponse({ recent_alerts: [], recent_audit_logs: [] });
    }
    if (url.includes('/api/facilities')) {
      return mockApiResponse([
          { id: 1, facility_name: 'Facility A', facility_code: 'FAC-A', facility_type: 'Hospital', address: 'MG Road', latitude: 12.97, longitude: 77.59, minimum_storage_capacity: 5000, is_active: true },
        ]);
    }
    if (url.includes('/api/predictions')) {
      return mockApiResponse([]);
    }
    return mockApiResponse([]);
  });
}

describe('App routing (real App tree with lazy routes)', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
    window.history.pushState({}, '', '/');
  });

  it('redirects unauthenticated users from / to the login page', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/auth/session')) {
        return mockApiResponse({ authenticated: false, user: null, demo_enabled: true });
      }
      throw new Error('401');
    });
    render(<App />);
    await waitFor(() => expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument());
    // Demo buttons render only after the async /api/auth/session probe
    // resolves, so await the label instead of asserting synchronously.
    expect(await screen.findByText('Network Admin')).toBeInTheDocument();
  });

  it('renders the lazy-loaded dashboard for authenticated users at /', async () => {
    setSession();
    mockDashboardApi();
    render(<App />);
    await waitFor(() => expect(screen.getByText('Central Command Dashboard')).toBeInTheDocument());
  });

  it('lazy-loads the predictions route for authenticated users', async () => {
    setSession();
    mockDashboardApi();
    window.history.pushState({}, '', '/predictions');
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText('Predictive Stockout Intelligence')).toBeInTheDocument()
    );
  });

  it('redirects unknown paths back to the dashboard', async () => {
    setSession();
    mockDashboardApi();
    window.history.pushState({}, '', '/definitely-not-a-route');
    render(<App />);
    await waitFor(() => expect(screen.getByText('Central Command Dashboard')).toBeInTheDocument());
  });
});
