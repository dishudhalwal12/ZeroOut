import { mockApiResponse } from './factories';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthProvider } from '../contexts/AuthContext';
import { ExpiryPage } from '../pages/ExpiryPage';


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

async function renderPage(page: React.ReactElement) {
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      <AuthProvider>
        <MemoryRouter>{page}</MemoryRouter>
      </AuthProvider>,
    );
  });
  return utils;
}

const EXPIRY_ROWS = [
  {
    batch_id: 1,
    batch_number: 'MED-009-FAC-A-EXP',
    facility_id: 1,
    facility_name: 'Facility A - Apex Metro Medical Center',
    medicine_id: 9,
    medicine_name: 'Normal Saline 0.9% 500ml',
    quantity: 8,
    expiry_date: '2026-12-04',
    days_remaining: -5,
    expiry_category: 'Expired',
    expected_consumed_before_expiry: 0,
    quantity_at_risk: 8,
    recommended_action: 'DISPOSE_EXPIRED',
    action_rationale: 'Batch expired 5 day(s) ago. Quarantine and dispose.',
    demand_source: 'prediction',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 42,
    batch_number: 'MED-X-FAC-B-B01',
    facility_id: 2,
    facility_name: 'Facility B - Central Logistics Hub',
    medicine_id: 1,
    medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
    quantity: 40,
    expiry_date: '2026-12-18',
    days_remaining: 9,
    expiry_category: 'Critical',
    expected_consumed_before_expiry: 15,
    quantity_at_risk: 25,
    recommended_action: 'URGENT_REDISTRIBUTE',
    action_rationale: '25 of 40 units will expire within 9 days.',
    demand_source: 'no_history',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 3,
    batch_number: 'MED-004-FAC-C-B01',
    facility_id: 3,
    facility_name: 'Facility C - East Corridor Clinic',
    medicine_id: 4,
    medicine_name: 'Amoxicillin 500mg',
    quantity: 20,
    expiry_date: '2027-01-08',
    days_remaining: 30,
    expiry_category: 'Approaching Expiry',
    expected_consumed_before_expiry: 20,
    quantity_at_risk: 0,
    recommended_action: 'PRIORITIZE_FEFO_DISPENSE',
    action_rationale: 'Batch is in the 16–45 day approaching-expiry window with 30 day(s) remaining; monitor demand and prioritize FEFO rotation.',
    demand_source: 'prediction',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 4,
    batch_number: 'MED-005-FAC-D-B01',
    facility_id: 4,
    facility_name: 'Facility D - Faridabad District Hospital',
    medicine_id: 5,
    medicine_name: 'Paracetamol 650mg',
    quantity: 30,
    expiry_date: '2027-03-09',
    days_remaining: 90,
    expiry_category: 'Safe',
    expected_consumed_before_expiry: 10,
    quantity_at_risk: 20,
    recommended_action: 'REDUCE_REORDER_AND_MONITOR',
    action_rationale: '20 of 30 units are projected to remain unused at expiry.',
    demand_source: 'prediction',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 5,
    batch_number: 'MED-006-FAC-E-B01',
    facility_id: 5,
    facility_name: 'Facility E - Ghaziabad Trauma Center',
    medicine_id: 6,
    medicine_name: 'Atorvastatin 20mg',
    quantity: 5,
    expiry_date: '2027-02-07',
    days_remaining: 60,
    expiry_category: 'Safe',
    expected_consumed_before_expiry: 5,
    quantity_at_risk: 0,
    recommended_action: 'SAFE_HOLD',
    action_rationale: 'Coverage is healthy; no action required.',
    demand_source: 'prediction',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 6,
    batch_number: 'MED-007-FAC-F-B01',
    facility_id: 6,
    facility_name: 'Facility F - Jaipur Rural Health Center',
    medicine_id: 7,
    medicine_name: 'Salbutamol Inhaler 100mcg',
    quantity: 5,
    expiry_date: '2027-02-17',
    days_remaining: 70,
    expiry_category: 'Safe',
    expected_consumed_before_expiry: 5,
    quantity_at_risk: 0,
    recommended_action: 'CUSTOM_REVIEW',
    action_rationale: 'Custom review rationale.',
    demand_source: 'prediction',
    storage_requirements: 'Room Temperature (15-25C)',
  },
];

const OVERVIEW = {
  counts: { Expired: 1, Critical: 1, 'Approaching Expiry': 1, Safe: 3 },
  units: { Expired: 8, Critical: 40, 'Approaching Expiry': 20, Safe: 40 },
  total_batches: 460,
  at_risk_batches: EXPIRY_ROWS,
};

function mockExpiryGet() {
  return vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
    if (url.includes('/api/expiry/overview')) return mockApiResponse(OVERVIEW);
    if (url.includes('/api/inventory')) {
      return mockApiResponse([
          {
            id: 11,
            facility_name: 'Facility A - Apex Metro Medical Center',
            medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
          },
        ]);
    }
    return mockApiResponse([]);
  });
}

describe('ExpiryPage interactions', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('renders FEFO stat cards, action badges and rationale, and filters by search/category', async () => {
    mockExpiryGet();
    await renderPage(<ExpiryPage />);
    expect(await screen.findByText('MED-009-FAC-A-EXP')).toBeInTheDocument();
    expect(screen.getByText('Dispose expired')).toBeInTheDocument();
    expect(screen.getByText('Urgent redistribute')).toBeInTheDocument();
    expect(screen.getByText('Prioritize FEFO')).toBeInTheDocument();
    expect(screen.getByText('Reduce reorder')).toBeInTheDocument();
    expect(screen.getByText('Safe hold')).toBeInTheDocument();
    expect(screen.getByText('CUSTOM_REVIEW')).toBeInTheDocument();
    expect(screen.getByText('Demand estimate: no consumption history')).toBeInTheDocument();
    expect(screen.getByText(/Expired Batches/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search batches'), { target: { value: 'MED-X-FAC-B-B01' } });
    expect(screen.getByText('25 of 40 units will expire within 9 days.')).toBeInTheDocument();
    expect(screen.queryByText('MED-009-FAC-A-EXP')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search batches'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Filter by expiry category'), { target: { value: 'Expired' } });
    expect(screen.getByText('MED-009-FAC-A-EXP')).toBeInTheDocument();
    expect(screen.queryByText('MED-X-FAC-B-B01')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search batches'), { target: { value: 'no-such-batch' } });
    expect(screen.getByText('No at-risk batches match your filter')).toBeInTheDocument();
  });

  it('registers a new batch through the add-batch form and supports cancel', async () => {
    mockExpiryGet();
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({}));
    await renderPage(<ExpiryPage />);
    expect(await screen.findByText('MED-009-FAC-A-EXP')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Add Batch/i }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByLabelText('Batch Number')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Add Batch/i }));
    fireEvent.change(screen.getByLabelText('Select Facility and Medicine'), { target: { value: '11' } });
    fireEvent.change(screen.getByLabelText('Batch Number'), { target: { value: 'TEST-BATCH-77' } });
    fireEvent.change(screen.getByLabelText('Batch Quantity'), { target: { value: '25' } });
    fireEvent.change(screen.getByLabelText('Batch Expiry Date'), { target: { value: '2027-06-01' } });
    fireEvent.change(screen.getByLabelText('Storage Requirements'), {
      target: { value: 'Cold Chain (2-8C)' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save Batch' }));

    expect(await screen.findByText('Added batch TEST-BATCH-77 to inventory.')).toBeInTheDocument();
    expect(postSpy).toHaveBeenCalledWith(
      '/api/batches',
      expect.objectContaining({
        inventory_id: 11,
        batch_number: 'TEST-BATCH-77',
        quantity: 25,
        expiry_date: '2027-06-01',
        storage_requirements: 'Cold Chain (2-8C)',
      }),
    );
  });

  it('surfaces add-batch failures', async () => {
    mockExpiryGet();
    vi.spyOn(api, 'post').mockRejectedValue(new Error('duplicate batch number'));
    await renderPage(<ExpiryPage />);
    expect(await screen.findByText('MED-009-FAC-A-EXP')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Add Batch/i }));
    fireEvent.change(screen.getByLabelText('Select Facility and Medicine'), { target: { value: '11' } });
    fireEvent.change(screen.getByLabelText('Batch Number'), { target: { value: 'TEST-BATCH-77' } });
    fireEvent.change(screen.getByLabelText('Batch Expiry Date'), { target: { value: '2027-06-01' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Batch' }));
    expect(await screen.findByText('duplicate batch number')).toBeInTheDocument();
  });

  it('disposes a batch through the confirm dialog', async () => {
    mockExpiryGet();
    const deleteSpy = vi.spyOn(api, 'delete').mockResolvedValue(mockApiResponse({}));
    await renderPage(<ExpiryPage />);
    expect(await screen.findByText('MED-X-FAC-B-B01')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Dispose / remove batch MED-X-FAC-B-B01' }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Remove Batch' }));
    expect(await screen.findByText('Removed batch MED-X-FAC-B-B01 from inventory.')).toBeInTheDocument();
    expect(deleteSpy).toHaveBeenCalledWith('/api/batches/42');
  });

  it('surfaces delete failures and closes the dialog', async () => {
    mockExpiryGet();
    vi.spyOn(api, 'delete').mockRejectedValue(new Error('delete failed'));
    await renderPage(<ExpiryPage />);
    expect(await screen.findByText('MED-X-FAC-B-B01')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Dispose / remove batch MED-X-FAC-B-B01' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Batch' }));
    expect(await screen.findByText('delete failed')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('surfaces expiry load failures', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('expiry service down'));
    await renderPage(<ExpiryPage />);
    expect(await screen.findByText('expiry service down')).toBeInTheDocument();
  });
});

