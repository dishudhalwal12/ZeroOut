import { mockApiResponse } from './factories';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthProvider } from '../contexts/AuthContext';


import { RedistributionPage } from '../pages/RedistributionPage';
import { api } from '../services/api';

function setSession(role = 'System Administrator') {
  window.localStorage.setItem(
    'zeroout_user',
    JSON.stringify({
      id: 1,
      full_name: 'Test Admin',
      email: 'admin@zeroout.ai',
      role,
      facility_id: null,
      is_active: true,
    }),
  );
}

const PROPOSAL = {
  id: 7,
  source_facility_id: 2,
  source_facility_name: 'Facility B - Central Logistics Hub',
  destination_facility_id: 1,
  destination_facility_name: 'Facility A - Apex Metro Medical Center',
  medicine_id: 1,
  medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
  batch_id: 42,
  batch_number: 'MED-X-FAC-B-B01',
  batch_expiry_date: '2027-01-18',
  recommended_quantity: 18,
  distance_km: 5.2,
  estimated_transport_days: 0.27,
  donor_stock_before: 100,
  donor_stock_after: 82,
  donor_safety_stock: 10,
  receiver_stock_before: 5,
  receiver_stock_after: 23,
  expiry_validation: 'Valid (40d remaining; exceeds 0.27d transit + 7d buffer)',
  expected_benefit: 'Extends receiver coverage by +9.0 days; preserves donor safety stock (82 >= 10)',
  validation_status: 'Validated',
  reason: 'Facility A faces shortage; Facility B holds surplus units above safety stock.',
  priority: 'critical',
  status: 'pending',
};

const CRITICAL_MATCHED = {
  id: 90,
  facility_id: 1,
  medicine_id: 1,
  facility_name: 'Facility A - Apex Metro Medical Center',
  medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
  days_of_stock: 2.5,
};

const CRITICAL_UNMATCHED = {
  id: 91,
  facility_id: 3,
  medicine_id: 2,
  facility_name: 'Facility C - East Corridor Clinic',
  medicine_name: 'Medicine Y (Norepinephrine 4mg)',
  days_of_stock: 1.3,
};

function mockRedistributionGet(proposals: unknown[], critical: unknown[]) {
  return vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
    if (url.includes('/api/redistribution/recommendations')) return mockApiResponse(proposals);
    if (url.includes('/api/predictions')) return mockApiResponse(critical);
    return mockApiResponse([]);
  });
}

function renderRedistribution() {
  return act(async () =>
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/redistribution']}>
          <Routes>
            <Route path="/redistribution" element={<RedistributionPage />} />
            <Route path="/procurement" element={<div>Procurement Planning Sentinel</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>,
    ),
  );
}

describe('RedistributionPage interactions', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('renders matched proposals plus unmatched critical shortages and navigates to procurement', async () => {
    mockRedistributionGet([PROPOSAL], [CRITICAL_MATCHED, CRITICAL_UNMATCHED]);
    await renderRedistribution();
    expect(await screen.findByText('MED-X-FAC-B-B01')).toBeInTheDocument();
    expect(screen.getByText(/100 → 82 units/)).toBeInTheDocument();
    expect(screen.getByText(/5 → 23 units/)).toBeInTheDocument();
    expect(screen.getByText(/Critical Shortages Without Safe Network Donor \(1\)/)).toBeInTheDocument();
    expect(screen.getByText('Medicine Y (Norepinephrine 4mg)')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Open Procurement Planning/i }));
    expect(await screen.findByText('Procurement Planning Sentinel')).toBeInTheDocument();
  });

  it('runs optimization with edited weights and creates a transfer proposal from a card', async () => {
    mockRedistributionGet([PROPOSAL], [CRITICAL_MATCHED]);
    const postSpy = vi.spyOn(api, 'post').mockImplementation(async (url: string) => {
      if (url.includes('/api/redistribution/analyze')) return mockApiResponse([PROPOSAL]);
      if (url.includes('/api/transfers')) return mockApiResponse({ id: 55, status: 'proposed' });
      return mockApiResponse({});
    });
    await renderRedistribution();
    expect(await screen.findByText('MED-X-FAC-B-B01')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Planning horizon in days'), { target: { value: '30' } });
    fireEvent.change(screen.getByLabelText('Unmet demand penalty weight'), { target: { value: '20' } });
    fireEvent.change(screen.getByLabelText('Transport distance weight'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: /Run Redistribution Optimization/i }));
    expect(
      await screen.findByText(/OR-Tools optimization generated 1 validated redistribution proposals\./),
    ).toBeInTheDocument();
    expect(postSpy).toHaveBeenCalledWith(
      '/api/redistribution/analyze',
      expect.objectContaining({ planning_days: 30, weight_unmet_demand: 20, weight_transport_cost: 2 }),
    );

    fireEvent.click(screen.getByRole('button', { name: /Create Transfer Proposal/i }));
    expect(
      await screen.findByText(/Transfer proposal created for 18 units of Medicine X/),
    ).toBeInTheDocument();
    expect(postSpy).toHaveBeenCalledWith('/api/transfers', {
      source_facility_id: 2,
      destination_facility_id: 1,
      medicine_id: 1,
      batch_id: 42,
      quantity: 18,
      transportation_time_days: 0.27,
    });
  });

  it('shows the empty state, surfaces analyze/create failures, and load failures', async () => {
    mockRedistributionGet([], []);
    vi.spyOn(api, 'post').mockRejectedValue(new Error('solver unavailable'));
    await renderRedistribution();
    expect(await screen.findByText('No redistribution proposals yet')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Run Redistribution Optimization/i }));
    expect(await screen.findByText('solver unavailable')).toBeInTheDocument();
  });

  it('surfaces transfer-creation failures from a proposal card', async () => {
    mockRedistributionGet([PROPOSAL], []);
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Transfer violates donor safety stock'));
    await renderRedistribution();
    expect(await screen.findByText('MED-X-FAC-B-B01')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Create Transfer Proposal/i }));
    expect(await screen.findByText('Transfer violates donor safety stock')).toBeInTheDocument();
  });

  it('surfaces initial load failures', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('network down'));
    await renderRedistribution();
    expect(await screen.findByText('network down')).toBeInTheDocument();
  });
});

