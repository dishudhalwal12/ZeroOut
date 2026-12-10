import React, { act } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider, useAuth } from '../contexts/AuthContext';
import { PredictionsPage } from '../pages/PredictionsPage';
import { api } from '../services/api';
import { makeUser, mockApiResponse, setSessionUser } from './factories';

const PRED = {
  id: 5,
  facility_id: 1,
  facility_name: 'Facility A - Apex Metro Medical Center',
  medicine_id: 1,
  medicine_name: 'Medicine X',
  medicine_code: 'MED-X',
  available_stock: 5,
  safety_stock: 10,
  predicted_daily_demand: 2.5,
  days_of_stock: 2,
  predicted_stockout_date: '2026-12-12',
  risk_level: 'Critical',
  model_name: 'Random Forest Regressor',
  mae: 0.4,
  rmse: 0.7,
  reorder_point: 24,
  confidence_note: 'Validated',
  contributing_factors: 'Usable stock (5) is at or below safety stock (10)',
};

async function renderPredictions() {
  setSessionUser(makeUser());
  return render(
    <AuthProvider>
      <MemoryRouter>
        <PredictionsPage />
      </MemoryRouter>
    </AuthProvider>,
  );
}

describe('PredictionsPage branch coverage', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders null DOS, missing band, null MAE confidence and no ML drivers', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(
      mockApiResponse([
        {
          ...PRED,
          days_of_stock: null,
          demand_low: null,
          demand_high: null,
          dos_low: null,
          dos_high: null,
          predicted_stockout_date: null,
          stockout_date_earliest: null,
          stockout_date_latest: null,
          mae: null,
          rmse: null,
          confidence_note: 'Low confidence: no history',
        },
      ]),
    );
    await renderPredictions();
    expect(await screen.findByText('∞ days')).toBeInTheDocument();
    expect(screen.getByText('No stockout in 180d')).toBeInTheDocument();
    expect(screen.getByText('Low confidence: no history')).toBeInTheDocument();
    expect(screen.queryByText(/80% band/)).not.toBeInTheDocument();
    expect(screen.queryByText(/ML feature drivers:/)).not.toBeInTheDocument();
  });

  it('renders full uncertainty band, DOS range, stockout range and ML drivers', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(
      mockApiResponse([
        {
          ...PRED,
          demand_low: 1.5,
          demand_high: 3.5,
          dos_low: 1.4,
          dos_high: 3.3,
          stockout_date_earliest: '2026-12-11',
          stockout_date_latest: '2026-12-20',
          model_feature_importances: { rolling_7d_mean: 0.6, lag_1: 0.4 },
        },
      ]),
    );
    await renderPredictions();
    expect(await screen.findByText(/80% band: 1\.5–3\.5\/day/)).toBeInTheDocument();
    expect(screen.getByText(/DOS range: 1\.4–3\.3 days/)).toBeInTheDocument();
    expect(screen.getByText(/stockout 2026-12-11 to 2026-12-20/)).toBeInTheDocument();
    expect(screen.getByText(/ML feature drivers:/)).toBeInTheDocument();
    expect(screen.getByText(/rolling_7d_mean \(60%\)/)).toBeInTheDocument();
  });

  it('renders DOS range without stockout range when earliest/latest are null', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(
      mockApiResponse([
        {
          ...PRED,
          dos_low: 1.4,
          dos_high: 3.3,
          stockout_date_earliest: null,
          stockout_date_latest: null,
        },
      ]),
    );
    await renderPredictions();
    expect(await screen.findByText(/DOS range: 1\.4–3\.3 days/)).toBeInTheDocument();
    expect(screen.queryByText(/stockout .* to /)).not.toBeInTheDocument();
  });

  it('filters by medicine code and shows empty state for no match', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([PRED]));
    await renderPredictions();
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search predictions'), { target: { value: 'MED-X' } });
    expect(screen.getByText('Medicine X')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search predictions'), { target: { value: 'zzz-no-match' } });
    expect(screen.getByText('No predictions match your filter')).toBeInTheDocument();
  });

  it('surfaces compare failure and dismisses the error banner', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/compare')) throw new Error('Compare exploded');
      return mockApiResponse([PRED]);
    });
    await renderPredictions();
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Compare' }));
    expect(await screen.findByText(/Compare exploded/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
    await waitFor(() => expect(screen.queryByText(/Compare exploded/)).not.toBeInTheDocument());
  });

  it('compare modal: backdrop closes, inner click does not, null metrics show N/A', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/compare')) {
        return mockApiResponse({
          prediction_id: 5,
          selected_model: 'Moving Average (Baseline)',
          history_days: 10,
          confidence_note: 'Baseline only',
          models: [{ model: 'Moving Average (Baseline)', mae: null, rmse: null }],
          demand_low: 1,
          demand_high: 4,
          model_feature_importances: { rolling_7d_mean: 1 },
        });
      }
      return mockApiResponse([PRED]);
    });
    await renderPredictions();
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Compare' }));
    expect(await screen.findByText('ML Model Validation Comparison')).toBeInTheDocument();
    expect(screen.getAllByText('N/A')).toHaveLength(2);
    expect(screen.getByRole('dialog').textContent).toContain('80% uncertainty band: 1–4 units/day');

    fireEvent.mouseDown(screen.getByText('ML Model Validation Comparison'));
    expect(screen.getByText('ML Model Validation Comparison')).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole('dialog'));
    await waitFor(() =>
      expect(screen.queryByText('ML Model Validation Comparison')).not.toBeInTheDocument(),
    );
  });

  it('polls through a running status before completing', async () => {
    let statusCalls = 0;
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/predictions/status')) {
        statusCalls += 1;
        return mockApiResponse(
          statusCalls === 1
            ? { status: 'running', is_running: true }
            : { status: 'completed', is_running: false },
        );
      }
      return mockApiResponse([PRED]);
    });
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ job_id: 'job-x', status: 'running' }));
    await renderPredictions();
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /run stockout analysis/i }));
    await waitFor(
      () => expect(screen.getByText(/forecasting completed for 1 facility-medicine pairs/i)).toBeInTheDocument(),
      { timeout: 4000 },
    );
    expect(statusCalls).toBeGreaterThanOrEqual(2);
  });

  it('falls back to current list length when the post-run refetch returns no data', async () => {
    let listCalls = 0;
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/predictions/status')) {
        return mockApiResponse({ status: 'completed', is_running: false });
      }
      listCalls += 1;
      if (listCalls === 1) return mockApiResponse([PRED]);
      throw new Error('refetch failed');
    });
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ job_id: 'job-y', status: 'running' }));
    await renderPredictions();
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /run stockout analysis/i }));
    await waitFor(() =>
      expect(screen.getByText(/forecasting completed for 1 facility-medicine pairs/i)).toBeInTheDocument(),
    );
  });

  it('surfaces run failure in the error banner', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse([PRED]));
    vi.spyOn(api, 'post').mockRejectedValue(new Error('Run exploded'));
    await renderPredictions();
    expect(await screen.findByText('Medicine X')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /run stockout analysis/i }));
    expect(await screen.findByText(/Run exploded/)).toBeInTheDocument();
  });

  it('shows and dismisses the initial query error banner', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('Preds unavailable'));
    await renderPredictions();
    expect(await screen.findByText(/Preds unavailable/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /dismiss error/i }));
    await waitFor(() => expect(screen.queryByText(/Preds unavailable/)).not.toBeInTheDocument());
  });
});

const Probe: React.FC = () => {
  const { user, loading, login, logout } = useAuth();
  if (loading) return <p>Resolving session…</p>;
  return (
    <div>
      <p>{user ? user.email : 'anonymous'}</p>
      <button type="button" onClick={() => void login('network@zeroout.ai', 'TestPassword!26')}>
        Login probe
      </button>
      <button type="button" onClick={() => void logout()}>
        Logout probe
      </button>
    </div>
  );
};

function renderProbe() {
  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

describe('AuthContext branch coverage', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('ignores malformed cached profile JSON', async () => {
    window.localStorage.setItem('zeroout_user', '{bad json');
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: false, demo_enabled: false, demo_roles: [], user: null }));
    
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
  });

  it('ignores cached profile with a non-numeric id', async () => {
    window.localStorage.setItem('zeroout_user', JSON.stringify({ id: 'x', email: 'a@b.co' }));
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: false, demo_enabled: false, demo_roles: [], user: null }));
    
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
  });

  it('restores session via the session probe when no profile is cached', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: true, demo_enabled: false, user: makeUser({ email: 'restored@zeroout.ai' }) }));
    renderProbe();
    expect(await screen.findByText('restored@zeroout.ai')).toBeInTheDocument();
  });

  it('survives storage failure while caching the restored profile', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: true, demo_enabled: false, user: makeUser({ email: 'restored@zeroout.ai' }) }));
    const original = window.localStorage.setItem;
    window.localStorage.setItem = () => {
      throw new Error('storage unavailable');
    };
    try {
      renderProbe();
      expect(await screen.findByText('restored@zeroout.ai')).toBeInTheDocument();
    } finally {
      window.localStorage.setItem = original;
    }
  });

  it('handles a string rejection from the session probe without a response object', async () => {
    vi.spyOn(api, 'get').mockRejectedValue('boom-string');
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
  });

  it('clears the profile when /me rejects with a 401 response', async () => {
    vi.spyOn(api, 'get').mockRejectedValue({ response: { status: 401 } });
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('ignores a late session-probe resolution after unmount (cancelled)', async () => {
    let resolveMe: (v: unknown) => void = () => undefined;
    vi.spyOn(api, 'get').mockImplementation(() => new Promise((res) => { resolveMe = res; }));
    const { unmount } = renderProbe();
    unmount();
    await act(async () => {
      resolveMe(mockApiResponse(makeUser()));
    });
  });

  it('ignores a late session-probe rejection after unmount (cancelled)', async () => {
    let rejectMe: (e: unknown) => void = () => undefined;
    vi.spyOn(api, 'get').mockImplementation(() => new Promise((_res, rej) => { rejectMe = rej; }));
    const { unmount } = renderProbe();
    unmount();
    await act(async () => {
      rejectMe({ response: { status: 401 } });
    });
  });

  it('login still sets the user when profile caching throws', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: false, demo_enabled: false, demo_roles: [], user: null }));
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ user: makeUser() }));
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    const original = window.localStorage.setItem;
    window.localStorage.setItem = () => {
      throw new Error('storage unavailable');
    };
    try {
      fireEvent.click(screen.getByRole('button', { name: /login probe/i }));
      expect(await screen.findByText('network@zeroout.ai')).toBeInTheDocument();
    } finally {
      window.localStorage.setItem = original;
    }
  });

  it('logout failure still clears the local user', async () => {
    setSessionUser(makeUser());
    vi.spyOn(api, 'post').mockRejectedValue(new Error('logout exploded'));
    renderProbe();
    expect(await screen.findByText('network@zeroout.ai')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /logout probe/i }));
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('logout still clears the user when storage removal throws', async () => {
    setSessionUser(makeUser());
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ detail: 'Logged out' }));
    renderProbe();
    expect(await screen.findByText('network@zeroout.ai')).toBeInTheDocument();
    const original = window.localStorage.removeItem;
    window.localStorage.removeItem = () => {
      throw new Error('storage unavailable');
    };
    try {
      fireEvent.click(screen.getByRole('button', { name: /logout probe/i }));
      expect(await screen.findByText('anonymous')).toBeInTheDocument();
    } finally {
      window.localStorage.removeItem = original;
    }
  });

  it('useAuth outside the provider throws', () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    expect(() => render(<Probe />)).toThrow('useAuth must be used inside AuthProvider');
    errSpy.mockRestore();
  });
});
