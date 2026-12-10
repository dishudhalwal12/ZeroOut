import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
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

