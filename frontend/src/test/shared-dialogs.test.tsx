import { mockApiResponse } from './factories';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ConfirmDialog } from '../components/UI';
import { AuthProvider } from '../contexts/AuthContext';

import { PredictionsPage } from '../pages/PredictionsPage';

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
        return mockApiResponse({
            prediction_id: 5,
            selected_model: 'Random Forest Regressor',
            history_days: 90,
            confidence_note: 'Chronological holdout',
            models: [{ model: 'Random Forest Regressor', mae: 0.4, rmse: 0.7 }],
          });
      }
      return mockApiResponse([PRED]);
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
