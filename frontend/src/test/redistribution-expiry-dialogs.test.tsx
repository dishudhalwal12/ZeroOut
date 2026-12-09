import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ConfirmDialog } from '../components/UI';
import { AuthProvider } from '../contexts/AuthContext';
import { ExpiryPage } from '../pages/ExpiryPage';
import { PredictionsPage } from '../pages/PredictionsPage';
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
  window.localStorage.setItem('zeroout_token', 'test-token');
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

const PROPOSAL = {
  id: 7,
  source_facility_id: 2,
  source_facility_name: 'Facility B - Metro Central Medical Hub',
  destination_facility_id: 1,
  destination_facility_name: 'Facility A - City General Hospital',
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
  facility_name: 'Facility A - City General Hospital',
  medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
  days_of_stock: 2.5,
};

const CRITICAL_UNMATCHED = {
  id: 91,
  facility_id: 3,
  medicine_id: 2,
  facility_name: 'Facility C - Eastside Community Clinic',
  medicine_name: 'Medicine Y (Norepinephrine 4mg)',
  days_of_stock: 1.3,
};

function mockRedistributionGet(proposals: unknown[], critical: unknown[]) {
  return vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
    if (url.includes('/api/redistribution/recommendations')) return { data: proposals } as never;
    if (url.includes('/api/predictions')) return { data: critical } as never;
    return { data: [] } as never;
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
      if (url.includes('/api/redistribution/analyze')) return { data: [PROPOSAL] } as never;
      if (url.includes('/api/transfers')) return { data: { id: 55, status: 'proposed' } } as never;
      return { data: {} } as never;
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

const EXPIRY_ROWS = [
  {
    batch_id: 1,
    batch_number: 'MED-009-FAC-A-EXP',
    facility_id: 1,
    facility_name: 'Facility A - City General Hospital',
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
    facility_name: 'Facility B - Metro Central Medical Hub',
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
    demand_source: 'default_fallback',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 3,
    batch_number: 'MED-004-FAC-C-B01',
    facility_id: 3,
    facility_name: 'Facility C - Eastside Community Clinic',
    medicine_id: 4,
    medicine_name: 'Amoxicillin 500mg',
    quantity: 20,
    expiry_date: '2027-01-08',
    days_remaining: 30,
    expiry_category: 'Approaching Expiry',
    expected_consumed_before_expiry: 20,
    quantity_at_risk: 0,
    recommended_action: 'PRIORITIZE_FEFO_DISPENSE',
    action_rationale: 'Batch enters the 45-day window and is projected to clear.',
    demand_source: 'prediction',
    storage_requirements: 'Room Temperature (15-25C)',
  },
  {
    batch_id: 4,
    batch_number: 'MED-005-FAC-D-B01',
    facility_id: 4,
    facility_name: 'Facility D - North District Hospital',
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
    facility_name: 'Facility E - South Trauma Center',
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
    facility_name: 'Facility F - West Rural Health Center',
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
    if (url.includes('/api/expiry/overview')) return { data: OVERVIEW } as never;
    if (url.includes('/api/inventory')) {
      return {
        data: [
          {
            id: 11,
            facility_name: 'Facility A - City General Hospital',
            medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
          },
        ],
      } as never;
    }
    return { data: [] } as never;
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
    expect(screen.getByText('Demand estimate: default fallback (no prediction yet)')).toBeInTheDocument();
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
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue({ data: {} } as never);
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
    const deleteSpy = vi.spyOn(api, 'delete').mockResolvedValue({ data: {} } as never);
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

describe('Shared dialog accessibility', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('ConfirmDialog focuses Cancel first and disables confirm while busy', () => {
    const { rerender } = render(
      <ConfirmDialog
        open
        title="Delete thing"
        message="Really delete?"
        confirmLabel="Delete"
        danger
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    );
    const cancel = screen.getByRole('button', { name: 'Cancel' });
    expect(document.activeElement).toBe(cancel);
    expect(screen.getByRole('button', { name: 'Delete' })).not.toBeDisabled();

    rerender(
      <ConfirmDialog
        open
        title="Delete thing"
        message="Really delete?"
        confirmLabel="Delete"
        danger
        busy
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    );
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
  });

  it('Predictions compare modal traps focus, closes on Escape, and restores focus', async () => {
    const PRED = {
      id: 5,
      facility_id: 1,
      facility_name: 'Facility A',
      medicine_id: 1,
      medicine_name: 'Medicine X',
      medicine_code: 'MED-X',
      available_stock: 5,
      safety_stock: 10,
      predicted_daily_demand: 2,
      days_of_stock: 2.5,
      predicted_stockout_date: '2026-12-12',
      risk_level: 'Critical',
      model_name: 'Random Forest Regressor',
      mae: 0.4,
      rmse: 0.7,
      reorder_point: 24,
      confidence_note: 'Validated',
      contributing_factors: 'Usable stock is at or below safety stock',
    };
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/compare')) {
        return {
          data: {
            prediction_id: 5,
            selected_model: 'Random Forest Regressor',
            history_days: 90,
            confidence_note: 'Chronological holdout',
            models: [{ model: 'Random Forest Regressor', mae: 0.4, rmse: 0.7 }],
          },
        } as never;
      }
      return { data: [PRED] } as never;
    });
    await renderPage(<PredictionsPage />);
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();
    const compareBtn = screen.getByRole('button', { name: 'Compare' });
    compareBtn.focus();
    fireEvent.click(compareBtn);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toBeInTheDocument();
    const closeBtn = screen.getByRole('button', { name: 'Close' });
    expect(document.activeElement).toBe(closeBtn);

    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(closeBtn);
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(closeBtn);

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(document.activeElement).toBe(compareBtn);
  });
});
