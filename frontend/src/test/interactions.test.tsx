import { mockApiResponse } from './factories';
import { act, render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import axios from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider, useAuth } from '../contexts/AuthContext';
import { FacilitiesPage } from '../pages/FacilitiesPage';
import { MedicinesPage } from '../pages/MedicinesPage';
import { InventoryPage } from '../pages/InventoryPage';
import { PredictionsPage } from '../pages/PredictionsPage';
import { ProcurementPage } from '../pages/ProcurementPage';
import { TransfersPage } from '../pages/TransfersPage';
import { UsersPage } from '../pages/UsersPage';
import { AlertsPage } from '../pages/AlertsPage';
import { SettingsPage } from '../pages/SettingsPage';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { api, getErrorMessage } from '../services/api';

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

const FACILITY_A = {
  id: 1,
  facility_name: 'Facility A - Apex Metro Medical Center',
  facility_code: 'FAC-A',
  facility_type: 'Tertiary Hospital',
  address: 'Connaught Place, New Delhi',
  latitude: 12.97,
  longitude: 77.59,
  minimum_storage_capacity: 5000,
  is_active: true,
};
const FACILITY_B = {
  ...FACILITY_A,
  id: 2,
  facility_name: 'Facility B - Central Logistics Hub',
  facility_code: 'FAC-B',
};

describe('FacilitiesPage interactions', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('creates a facility, filters by search, and deletes via confirm dialog', async () => {
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse(FACILITY_A));
    const deleteSpy = vi.spyOn(api, 'delete').mockResolvedValue(mockApiResponse({}));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([FACILITY_A, FACILITY_B]));

    await renderPage(<FacilitiesPage />);
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Facility B - Central Logistics Hub' })).toBeInTheDocument()
    );

    fireEvent.change(screen.getByLabelText('Search facilities'), { target: { value: 'FAC-A' } });
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: 'Facility B - Central Logistics Hub' })).not.toBeInTheDocument()
    );

    fireEvent.click(screen.getByRole('button', { name: /add facility/i }));
    fireEvent.change(screen.getByLabelText('Facility Name'), { target: { value: 'Facility Z' } });
    fireEvent.change(screen.getByLabelText('Facility Code'), { target: { value: 'FAC-Z' } });
    fireEvent.change(screen.getByLabelText('Facility Type'), { target: { value: 'Clinic' } });
    fireEvent.change(screen.getByLabelText('Facility Address'), { target: { value: 'Somewhere' } });
    fireEvent.click(screen.getByRole('button', { name: /save facility/i }));
    await waitFor(() => expect(screen.getByText(/Added facility Facility Z\./i)).toBeInTheDocument());
    expect(postSpy).toHaveBeenCalledWith('/api/facilities', expect.objectContaining({ facility_code: 'FAC-Z' }));

    fireEvent.click(screen.getByRole('button', { name: /delete facility facility a/i }));
    await waitFor(() => expect(screen.getByText(/Delete Facility A/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /^Delete$/i }));
    await waitFor(() => expect(screen.getByText(/Deleted facility Facility A/i)).toBeInTheDocument());
    expect(deleteSpy).toHaveBeenCalledWith('/api/facilities/1');
  });

  it('shows an error banner when facility creation fails', async () => {
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Facility code already exists'));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([]));
    await renderPage(<FacilitiesPage />);
    await waitFor(() => expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /add facility/i }));
    fireEvent.change(screen.getByLabelText('Facility Name'), { target: { value: 'Dup' } });
    fireEvent.change(screen.getByLabelText('Facility Code'), { target: { value: 'FAC-A' } });
    fireEvent.change(screen.getByLabelText('Facility Type'), { target: { value: 'Clinic' } });
    fireEvent.change(screen.getByLabelText('Facility Address'), { target: { value: 'X' } });
    fireEvent.click(screen.getByRole('button', { name: /save facility/i }));
    await waitFor(() => expect(screen.getByText(/Facility code already exists/i)).toBeInTheDocument());
  });
});

describe('MedicinesPage interactions', () => {
  const MED_X = {
    id: 1,
    medicine_name: 'Medicine X (Ceftriaxone 1g Inj)',
    generic_name: 'Ceftriaxone Sodium',
    medicine_code: 'MED-X',
    category: 'Antibiotics',
    unit: 'vial',
    criticality: 'Critical',
    minimum_safety_stock: 10,
    unit_price: 85,
    storage_requirements: 'Room Temperature (15-25C)',
    is_active: true,
  };

  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('creates a medicine, searches, and deletes via confirm dialog', async () => {
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse(MED_X));
    const deleteSpy = vi.spyOn(api, 'delete').mockResolvedValue(mockApiResponse({}));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([MED_X]));

    await renderPage(<MedicinesPage />);
    await waitFor(() => expect(screen.getByText('Ceftriaxone Sodium')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /add medicine/i }));
    fireEvent.change(screen.getByLabelText('Medicine Name'), { target: { value: 'New Drug' } });
    fireEvent.change(screen.getByLabelText('Generic Name'), { target: { value: 'NewGeneric' } });
    fireEvent.change(screen.getByLabelText('Medicine Code'), { target: { value: 'MED-099' } });
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'Vaccines' } });
    fireEvent.change(screen.getByLabelText('Unit'), { target: { value: 'strip' } });
    fireEvent.click(screen.getByRole('button', { name: /save medicine/i }));
    await waitFor(() => expect(screen.getByText(/Added New Drug to catalogue\./i)).toBeInTheDocument());
    expect(postSpy).toHaveBeenCalledWith('/api/medicines', expect.objectContaining({ medicine_code: 'MED-099' }));

    fireEvent.click(screen.getByRole('button', { name: /delete medicine medicine x/i }));
    await waitFor(() => expect(screen.getByText(/Delete Medicine X/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /^Delete$/i }));
    await waitFor(() => expect(screen.getByText(/Deleted Medicine X/i)).toBeInTheDocument());
    expect(deleteSpy).toHaveBeenCalledWith('/api/medicines/1');
  });
});

describe('InventoryPage interactions', () => {
  const ROW = {
    id: 11,
    facility_id: 1,
    facility_name: 'Facility A',
    medicine_id: 1,
    medicine_name: 'Medicine X',
    medicine_code: 'MED-X',
    unit: 'vial',
    criticality: 'Critical',
    minimum_safety_stock: 10,
    total_quantity: 5,
    reserved_quantity: 0,
    available_quantity: 5,
  };

  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('edits total quantity and saves, with cancel path', async () => {
    const putSpy = vi.spyOn(api, 'put').mockResolvedValue(mockApiResponse(ROW));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([ROW]));

    await renderPage(<InventoryPage />);
    await waitFor(() => expect(screen.getByText('Medicine X')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));
    const input = screen.getByLabelText('Edit total quantity') as HTMLInputElement;
    fireEvent.change(input, { target: { value: '42' } });
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByLabelText('Edit total quantity')).not.toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));
    fireEvent.change(screen.getByLabelText('Edit total quantity'), { target: { value: '42' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.getByText(/Updated inventory #11 total quantity to 42\./i)).toBeInTheDocument());
    expect(putSpy).toHaveBeenCalledWith('/api/inventory/11', { total_quantity: 42 });
  });
});

describe('PredictionsPage interactions', () => {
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
    contributing_factors: 'Usable stock (5) is at or below safety stock (10)',
  };

  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('runs analysis, compares models, closes dialog, and filters by risk', async () => {
    const getSpy = vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/compare')) {
        return mockApiResponse({
            prediction_id: 5,
            selected_model: 'Random Forest Regressor',
            history_days: 90,
            confidence_note: 'Chronological holdout',
            models: [
              { model: 'Moving Average (Baseline)', mae: 0.9, rmse: 1.2 },
              { model: 'Random Forest Regressor', mae: 0.4, rmse: 0.7 },
            ],
            demand_low: 1.5,
            demand_high: 3.5,
            model_feature_importances: { rolling_7d_mean: 0.6, lag_1: 0.4 },
          });
      }
      if (url.includes('/predictions/status')) {
        return mockApiResponse({ status: 'completed', is_running: false, job_id: 'job-1' });
      }
      return mockApiResponse([PRED, { ...PRED, id: 6, medicine_id: 2, medicine_name: 'Medicine Y' }]);
    });
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ job_id: 'job-1', status: 'running' }));

    await renderPage(<PredictionsPage />);
    await waitFor(() => expect(screen.getByText('Medicine X')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /run stockout analysis/i }));
    await waitFor(() =>
      expect(screen.getByText(/forecasting completed for 2 facility-medicine pairs/i)).toBeInTheDocument()
    );
    expect(postSpy).toHaveBeenCalledWith('/api/predictions/run', {});

    fireEvent.click(screen.getAllByRole('button', { name: 'Compare' })[0]);
    await waitFor(() => expect(screen.getByText('ML Model Validation Comparison')).toBeInTheDocument());
    expect(screen.getByText(/90 days/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByText('ML Model Validation Comparison')).not.toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Filter by risk level'), { target: { value: 'Critical' } });
    await waitFor(() =>
      expect(getSpy).toHaveBeenCalledWith(expect.stringContaining('risk_level=Critical'), expect.anything())
    );
  });
});

describe('ProcurementPage interactions', () => {
  const PENDING_REC = {
    id: 7,
    facility_id: 1,
    facility_name: 'Facility A',
    medicine_id: 2,
    medicine_name: 'Medicine Y',
    medicine_code: 'MED-Y',
    recommended_quantity: 40,
    required_by_date: '2026-12-20',
    lead_time_days: 7,
    urgency: 'critical',
    estimated_cost: 8800,
    explanation: 'Expected demand exceeds stock',
    status: 'pending',
  };
  const APPROVED_REC = { ...PENDING_REC, id: 8, status: 'approved' };
  const PO = {
    id: 3,
    facility_name: 'Facility A',
    supplier_name: 'MedCore National Supply',
    medicine_name: 'Medicine Y',
    quantity: 40,
    order_date: '2026-12-01',
    expected_delivery_date: '2026-12-08',
    status: 'confirmed',
  };

  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('approves, rejects, creates PO, receives PO, and runs analysis', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/procurement/recommendations')) return mockApiResponse([PENDING_REC, APPROVED_REC]);
      if (url.includes('/purchase-orders')) return mockApiResponse([PO]);
      if (url.includes('/suppliers')) {
        return mockApiResponse([{ id: 1, supplier_name: 'MedCore National Supply', average_lead_time_days: 5 }]);
      }
      return mockApiResponse([]);
    });
    const postSpy = vi.spyOn(api, 'post').mockImplementation(async (url: string) => {
      if (url.includes('/procurement/analyze')) return mockApiResponse([PENDING_REC]);
      if (url.includes('/approve') || url.includes('/reject')) {
        return mockApiResponse({ ...PENDING_REC, status: 'approved' });
      }
      return mockApiResponse({});
    });

    await renderPage(<ProcurementPage />);
    await waitFor(() => expect(screen.getByText('Intelligent Procurement Planning')).toBeInTheDocument());
    await waitFor(() => expect(screen.getAllByRole('button', { name: /approve/i }).length).toBeGreaterThan(0));

    fireEvent.click(screen.getByRole('button', { name: /approve/i }));
    await waitFor(() => expect(screen.getByText(/recommendation #7 approved\./i)).toBeInTheDocument());
    expect(postSpy).toHaveBeenCalledWith('/api/procurement/recommendations/7/approve');

    fireEvent.click(screen.getByRole('button', { name: /reject/i }));
    await waitFor(() => expect(screen.getByText(/recommendation #7 rejected\./i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /create po/i }));
    await waitFor(() => expect(screen.getByText(/Created Purchase Order for 40 units/i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /mark received/i }));
    await waitFor(() => expect(screen.getByText(/Purchase Order #3 received/i)).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Planning period days'), { target: { value: '14' } });
    fireEvent.click(screen.getByRole('button', { name: /analyze procurement/i }));
    await waitFor(() =>
      expect(screen.getByText(/Generated 1 procurement recommendations for 14-day/i)).toBeInTheDocument()
    );
  });
});

describe('TransfersPage interactions', () => {
  beforeEach(() => {
    setSession('Network Administrator');
    vi.restoreAllMocks();
  });

  it('approves, dispatches, receives, and rejects through confirm dialogs', async () => {
    const rows = [
      { id: 1, source_facility_name: 'Facility B', destination_facility_name: 'Facility A', medicine_name: 'Medicine X', batch_number: 'B1', quantity: 25, transportation_time_days: 0.5, status: 'proposed', created_at: '2026-12-05T00:00:00Z' },
      { id: 2, source_facility_name: 'Facility B', destination_facility_name: 'Facility A', medicine_name: 'Medicine X', batch_number: 'B2', quantity: 10, transportation_time_days: 0.5, status: 'approved', created_at: '2026-12-05T00:00:00Z' },
      { id: 3, source_facility_name: 'Facility B', destination_facility_name: 'Facility A', medicine_name: 'Medicine X', batch_number: 'B3', quantity: 10, transportation_time_days: 0.5, status: 'in_transit', created_at: '2026-12-05T00:00:00Z' },
    ];
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse(rows));
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({}));

    await renderPage(<TransfersPage />);
    await waitFor(() => expect(screen.getByText(/Batch: B1/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /approve/i }));
    await waitFor(() => expect(screen.getByText(/Approve transfer #1/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(postSpy).toHaveBeenCalledWith('/api/transfers/1/approve'));

    fireEvent.click(screen.getByRole('button', { name: /dispatch/i }));
    await waitFor(() => expect(screen.getByText(/Dispatch transfer #2/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(postSpy).toHaveBeenCalledWith('/api/transfers/2/dispatch'));

    fireEvent.click(screen.getByRole('button', { name: /confirm receipt/i }));
    await waitFor(() => expect(screen.getByText(/Confirm receipt of transfer #3/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(postSpy).toHaveBeenCalledWith('/api/transfers/3/receive'));

    fireEvent.click(screen.getByRole('button', { name: /reject/i }));
    await waitFor(() => expect(screen.getByText(/Reject transfer #1/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByText(/Reject transfer #1/i)).not.toBeInTheDocument());
  });
});

describe('UsersPage, AlertsPage and SettingsPage interactions', () => {
  beforeEach(() => {
    setSession();
    vi.restoreAllMocks();
  });

  it('creates a user through the form', async () => {
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({}));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([{ id: 2, full_name: 'Existing User', email: 'exist@zeroout.ai', role: 'Facility Manager', facility_id: 1, is_active: true }]));
    await renderPage(<UsersPage />);
    await waitFor(() => expect(screen.getByText('Existing User')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /add user/i }));
    fireEvent.change(screen.getByLabelText('Full Name'), { target: { value: 'New Person' } });
    fireEvent.change(screen.getByLabelText('Email Address'), { target: { value: 'new@zeroout.ai' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'TestPassword!26' } });
    fireEvent.click(screen.getByRole('button', { name: /create user/i }));
    await waitFor(() => expect(screen.getByText(/Created user new@zeroout\.ai\./i)).toBeInTheDocument());
    expect(postSpy).toHaveBeenCalledWith('/api/auth/register', expect.objectContaining({ email: 'new@zeroout.ai' }));
  });

  it('resolves an alert from the alerts page', async () => {
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({}));
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/alerts')) {
        return mockApiResponse([{ id: 9, severity: 'critical', title: 'Critical Stockout Risk: Medicine X at FAC-A', message: 'Low stock', is_resolved: false }]);
      }
      return mockApiResponse([{ id: 1, action: 'USER_LOGIN', entity_type: 'user', description: 'User logged in', timestamp: '2026-12-09T00:00:00Z' }]);
    });
    await renderPage(<AlertsPage />);
    await waitFor(() => expect(screen.getByText(/Critical Stockout Risk/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /resolve/i }));
    await waitFor(() => expect(postSpy).toHaveBeenCalledWith('/api/alerts/9/resolve'));
  });

  it('resets demo data from settings after confirmation', async () => {
    const postSpy = vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ stats: {} }));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([]));
    await renderPage(<SettingsPage />);
    await waitFor(() => expect(screen.getByText('Demo Dataset Reset')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /reset simulated demo data/i }));
    await waitFor(() => expect(screen.getByText('Reset Simulated Dataset')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /reset demo data/i }));
    await waitFor(() => expect(postSpy).toHaveBeenCalledWith('/api/admin/reset-demo'));
  });
});

describe('ErrorBoundary', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders children when healthy and a recovery panel when a child throws', () => {
    const ok = render(<ErrorBoundary><p>Healthy child</p></ErrorBoundary>);
    expect(screen.getByText('Healthy child')).toBeInTheDocument();
    ok.unmount();

    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const Boom: React.FC = () => {
      throw new Error('chunk load failed');
    };
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>
    );
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText(/Something went wrong loading this page/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /reload page/i })).toBeInTheDocument();
  });
});

describe('services/api interceptors and error normalisation', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('sends httpOnly session cookies via withCredentials, never a stored bearer token', async () => {
    expect(api.defaults.withCredentials).toBe(true);
    const handlers = (api.interceptors.request as unknown as { handlers: unknown[] }).handlers;
    expect(handlers).toHaveLength(0);
  });

  it('redirects to /login when a 401 cannot be refreshed', async () => {
    const err = new axios.AxiosError('Unauthorized');
    const withStatus = err as unknown as {
      response: { status: number; data: unknown };
      config: { url: string };
    };
    withStatus.response = { status: 401, data: { detail: 'expired' } };
    withStatus.config = { url: '/api/predictions' };
    vi.spyOn(axios, 'post').mockRejectedValue(new Error('refresh failed'));
    const handlers = (api.interceptors.response as unknown as { handlers: { rejected: (e: unknown) => Promise<never> }[] }).handlers;
    // Stub navigation so the interceptor's redirect to /login does not trip
    // jsdom's not-implemented navigation path (stderr noise).
    const stubLocation = { href: 'http://localhost/dashboard', pathname: '/dashboard' };
    const originalLocation = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: stubLocation,
    });
    try {
      await expect(handlers[0].rejected(err)).rejects.toBe(err);
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: originalLocation });
    }
    expect(stubLocation.href).toBe('/login');
  });

  it('normalises axios, pydantic-array, plain Error, and unknown failures', async () => {
    const axiosErr = new axios.AxiosError('Request failed');
    const shaped = axiosErr as unknown as { response: { status: number; data: unknown } };
    shaped.response = { status: 422, data: { detail: 'Quantity must be positive' } };
    expect(getErrorMessage(axiosErr)).toBe('Quantity must be positive');

    const arrayErr = new axios.AxiosError('Request failed');
    const shapedArray = arrayErr as unknown as { response: { status: number; data: unknown } };
    shapedArray.response = {
      status: 422,
      data: { detail: [{ msg: 'field required' }, { msg: 'invalid email' }] },
    };
    expect(getErrorMessage(arrayErr)).toBe('field required, invalid email');

    expect(getErrorMessage(new Error('Network boom'))).toBe('Network boom');
    expect(getErrorMessage('a string failure')).toBe('An unexpected error occurred');
    expect(getErrorMessage(null)).toBe('An unexpected error occurred');
  });
});

describe('AuthContext session bootstrap', () => {
  const Probe: React.FC = () => {
    const { user, loading } = useAuth();
    if (loading) return <p>Resolving session…</p>;
    return <p>{user ? user.email : 'anonymous'}</p>;
  };

  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('loads the current user from the session probe when no profile is cached', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: true, demo_enabled: false, user: { id: 3, full_name: 'Fetched User', email: 'fetched@zeroout.ai', role: 'Network Administrator', facility_id: null, is_active: true } }));
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>
    );
    await waitFor(() => expect(screen.getByText('fetched@zeroout.ai')).toBeInTheDocument());
  });

  it('clears a stale token when /api/auth/me fails', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('401'));
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>
    );
    await waitFor(() => expect(screen.getByText('anonymous')).toBeInTheDocument());
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('logs out by clearing stored session state', async () => {
    setSession();
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ detail: 'Logged out' }));
    const LogoutProbe: React.FC = () => {
      const { user, logout } = useAuth();
      return (
        <div>
          <p>{user ? user.email : 'anonymous'}</p>
          <button type="button" onClick={logout}>Log out probe</button>
        </div>
      );
    };
    render(
      <AuthProvider>
        <LogoutProbe />
      </AuthProvider>
    );
    expect(screen.getByText('admin@zeroout.ai')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /log out probe/i }));
    await waitFor(() => expect(screen.getByText('anonymous')).toBeInTheDocument());
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });
});
