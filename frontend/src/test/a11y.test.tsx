import React, { useState } from 'react';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { DashboardLayout } from '../layouts/DashboardLayout';



import { AccessibleChart, ConfirmDialog, LoadingSpinner } from '../components/UI';
import { makeUser } from './factories';


function mockMobileViewport() {
  const listeners = new Set<(event: { matches: boolean }) => void>();
  const mediaQuery = {
    matches: true,
    media: '(max-width: 1023px)',
    onchange: null,
    addEventListener: (_type: string, callback: (event: { matches: boolean }) => void) => {
      listeners.add(callback);
    },
    removeEventListener: (_type: string, callback: (event: { matches: boolean }) => void) => {
      listeners.delete(callback);
    },
    addListener: (callback: (event: { matches: boolean }) => void) => {
      listeners.add(callback);
    },
    removeListener: (callback: (event: { matches: boolean }) => void) => {
      listeners.delete(callback);
    },
    dispatchEvent: () => true,
  };
  vi.stubGlobal('matchMedia', vi.fn().mockReturnValue(mediaQuery));
}


describe('Accessibility contracts', () => {
  it('AccessibleChart exposes role=img plus an sr-only data table twin', () => {
    render(
      <AccessibleChart
        label="Stockout risk distribution"
        summary={[
          { label: 'Critical', value: 3 },
          { label: 'High', value: 5 },
        ]}
      >
        <div data-testid="plot" />
      </AccessibleChart>
    );

    expect(screen.getByRole('img', { name: 'Stockout risk distribution' })).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Stockout risk distribution' });
    expect(within(table).getByRole('columnheader', { name: 'Series' })).toBeInTheDocument();
    expect(within(table).getByRole('columnheader', { name: 'Value' })).toBeInTheDocument();
    expect(within(table).getByRole('rowheader', { name: 'Critical' })).toBeInTheDocument();
    expect(within(table).getByText('5')).toBeInTheDocument();
  });

  it('LoadingSpinner is an aria-live status region', () => {
    render(<LoadingSpinner label="Loading facilities..." />);
    const status = screen.getByRole('status');
    expect(status).toHaveAttribute('aria-live', 'polite');
    expect(status).toHaveTextContent('Loading facilities...');
  });

  it('ConfirmDialog wires ARIA, traps focus, closes on Escape and restores focus', async () => {
    const Harness: React.FC = () => {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            Open dialog
          </button>
          <ConfirmDialog
            open={open}
            title="Reset demo data"
            message="This will wipe demo changes."
            confirmLabel="Reset"
            danger
            onConfirm={() => setOpen(false)}
            onCancel={() => setOpen(false)}
          />
        </div>
      );
    };

    render(<Harness />);
    const trigger = screen.getByRole('button', { name: 'Open dialog' });
    trigger.focus();
    fireEvent.click(trigger);

    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog).toHaveAttribute('aria-labelledby');
    expect(dialog).toHaveAttribute('aria-describedby');
    expect(dialog.contains(document.activeElement)).toBe(true);

    fireEvent.keyDown(document, { key: 'Escape' });

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(document.activeElement).toBe(trigger);
  });

  it('ConfirmDialog keeps Tab focus inside the dialog', () => {
    render(
      <ConfirmDialog
        open
        title="Confirm transfer"
        message="Proceed?"
        onConfirm={() => {}}
        onCancel={() => {}}
      />
    );
    const buttons = within(screen.getByRole('dialog')).getAllByRole('button');
    const last = buttons[buttons.length - 1];
    last.focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(buttons[0]);
    buttons[0].focus();
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(last);
  });

  it('moves focus to main and announces the page on route change', async () => {
    render(
      <AuthProvider initialUser={makeUser()}>
        <MemoryRouter initialEntries={['/']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );
    const main = screen.getByRole('main');
    expect(main).toHaveAttribute('tabindex', '-1');
    fireEvent.click(screen.getByRole('link', { name: /stockout forecast/i }));
    await waitFor(() => expect(document.activeElement).toBe(main));
    expect(screen.getByText('Navigated to Stockout Forecast')).toBeInTheDocument();
  });

  it('DashboardLayout exposes a skip link, main landmark and keyboard backdrop', () => {
    render(
      <AuthProvider initialUser={makeUser()}>
        <MemoryRouter initialEntries={['/']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    const skip = screen.getByRole('link', { name: /skip to main content/i });
    expect(skip).toHaveAttribute('href', '#main-content');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content');

    fireEvent.click(screen.getByRole('button', { name: /open navigation/i }));
    expect(screen.getByRole('button', { name: /close navigation overlay/i })).toBeInTheDocument();
    window.localStorage.clear();
  });

  it('mobile drawer toggle exposes aria-expanded and aria-controls', () => {
    mockMobileViewport();
    render(
      <AuthProvider initialUser={makeUser()}>
        <MemoryRouter initialEntries={['/']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    const toggle = screen.getByRole('button', { name: /open navigation/i });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveAttribute('aria-controls', 'primary-navigation-drawer');
    expect(document.getElementById('primary-navigation-drawer')).not.toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    window.localStorage.clear();
    vi.unstubAllGlobals();
  });

  it('closed mobile drawer is inert, aria-hidden and invisible off-screen', () => {
    mockMobileViewport();
    render(
      <AuthProvider initialUser={makeUser()}>
        <MemoryRouter initialEntries={['/']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    const drawer = document.getElementById('primary-navigation-drawer')!;
    expect(drawer).toHaveAttribute('aria-hidden', 'true');
    expect(drawer).toHaveAttribute('inert');
    expect(drawer.className).toContain('max-lg:invisible');
    expect(drawer.className).toContain('-translate-x-full');
    window.localStorage.clear();
    vi.unstubAllGlobals();
  });

  it('open mobile drawer traps focus, inerts background and restores focus on Escape', async () => {
    mockMobileViewport();
    render(
      <AuthProvider initialUser={makeUser()}>
        <MemoryRouter initialEntries={['/']}>
          <DashboardLayout />
        </MemoryRouter>
      </AuthProvider>
    );

    const toggle = screen.getByRole('button', { name: /open navigation/i });
    const drawer = document.getElementById('primary-navigation-drawer')!;
    const pageWrapper = screen.getByRole('main').parentElement!;

    toggle.focus();
    fireEvent.click(toggle);

    expect(drawer).not.toHaveAttribute('inert');
    expect(drawer).not.toHaveAttribute('aria-hidden', 'true');
    expect(drawer.className).not.toContain('max-lg:invisible');
    expect(pageWrapper).toHaveAttribute('inert');
    expect(drawer.contains(document.activeElement)).toBe(true);

    const focusable = Array.from(
      drawer.querySelectorAll<HTMLElement>('button:not([disabled]), [href]')
    );
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    last.focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(toggle).toHaveAttribute('aria-expanded', 'false'));
    expect(document.activeElement).toBe(toggle);
    expect(pageWrapper).not.toHaveAttribute('inert');
    expect(drawer).toHaveAttribute('inert');
    window.localStorage.clear();
    vi.unstubAllGlobals();
  });

});
