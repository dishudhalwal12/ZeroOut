import { act, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { FacilitiesPage } from '../pages/FacilitiesPage';
import { InventoryPage } from '../pages/InventoryPage';
import { AlertsPage } from '../pages/AlertsPage';
import { ReportsPage } from '../pages/ReportsPage';
import { MedicinesPage } from '../pages/MedicinesPage';
import { PredictionsPage } from '../pages/PredictionsPage';
import { SettingsPage } from '../pages/SettingsPage';
import { UsersPage } from '../pages/UsersPage';
import { api } from '../services/api';

function setSession() {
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
}

function mockEmptyApi() {
  vi.spyOn(api, 'get').mockResolvedValue({ data: [] } as never);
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

describe('Page smoke tests', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('renders the Healthcare Facilities Network page', async () => {
    mockEmptyApi();
    await renderPage(<FacilitiesPage />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Healthcare Facilities Network');
  });

  it('renders the Network Inventory page', async () => {
    mockEmptyApi();
    await renderPage(<InventoryPage />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Network Inventory');
  });

  it('renders the Alerts & Audit Trail page', async () => {
    mockEmptyApi();
    await renderPage(<AlertsPage />);
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Alerts & Audit Trail');
    });
  });

  it('renders the Analytics & Reports page with accessible charts', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/reports/summary')) {
        return {
          data: {
            total_facilities: 12,
            total_medicines: 32,
            total_transfers: 4,
            critical_risk_count: 3,
            expiry_units: { Critical: 20, Safe: 300 },
            expiry_counts: { Critical: 2, Safe: 10 },
            risk_counts: { Critical: 3, Low: 20 },
            transfers_completed: 2,
            transfers_pending: 2,
            procurement_recommendations_count: 5,
            estimated_total_procurement_cost: 12000,
            estimated_wastage_value: 8000,
            preventable_shortages: 4,
            is_simulated_data: true,
          },
        };
      }
      return { data: [] };
    });

    await renderPage(<ReportsPage />);
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Analytics & Reports');
    });
    await waitFor(() => {
      expect(screen.getByRole('img', { name: /stockout risk breakdown/i })).toBeInTheDocument();
    });
    expect(screen.getByRole('img', { name: /inventory units by expiry category/i })).toBeInTheDocument();
    expect(screen.getAllByRole('table').length).toBeGreaterThanOrEqual(2);
  });

  it('renders the Medicine Catalogue page', async () => {
    mockEmptyApi();
    await renderPage(<MedicinesPage />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Medicine Catalogue');
  });

  it('renders the System Settings page', async () => {
    mockEmptyApi();
    await renderPage(<SettingsPage />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('System Settings');
  });

  it('renders the User & Role Management page', async () => {
    mockEmptyApi();
    await renderPage(<UsersPage />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('User & Role Management');
  });

  it('renders the Predictive Stockout Intelligence page', async () => {
    mockEmptyApi();
    await renderPage(<PredictionsPage />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Predictive Stockout Intelligence'
    );
  });
});
