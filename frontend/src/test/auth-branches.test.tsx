import React, { act } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { AuthProvider, useAuth, type User } from '../contexts/AuthContext';

import { api } from '../services/api';
import { makeUser, mockApiResponse } from './factories';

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

function renderProbe(initialUser?: User) {
  return render(
    <AuthProvider initialUser={initialUser}>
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

  it('ignores a malformed session payload', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse(null));
    
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
  });

  it('ignores a session user with a non-numeric id', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: true, demo_enabled: false, user: { id: 'x', email: 'a@b.co' } }));
    
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
  });

  it('restores session via the session probe when no profile is cached', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: true, demo_enabled: false, user: makeUser({ email: 'restored@zeroout.ai' }) }));
    renderProbe();
    expect(await screen.findByText('restored@zeroout.ai')).toBeInTheDocument();
  });

  it('restores the session into memory without writing to storage', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: true, demo_enabled: false, user: makeUser({ email: 'restored@zeroout.ai' }) }));
    renderProbe();
    expect(await screen.findByText('restored@zeroout.ai')).toBeInTheDocument();
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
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

  it('login sets the user in memory without writing to storage', async () => {
    vi.spyOn(api, 'get').mockResolvedValue(mockApiResponse({ authenticated: false, demo_enabled: false, demo_roles: [], user: null }));
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ user: makeUser() }));
    renderProbe();
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /login probe/i }));
    expect(await screen.findByText('network@zeroout.ai')).toBeInTheDocument();
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('logout failure still clears the local user', async () => {
    vi.spyOn(api, 'post').mockRejectedValue(new Error('logout exploded'));
    renderProbe(makeUser());
    expect(await screen.findByText('network@zeroout.ai')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /logout probe/i }));
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('logout clears the user and writes nothing to storage', async () => {
    vi.spyOn(api, 'post').mockResolvedValue(mockApiResponse({ detail: 'Logged out' }));
    renderProbe(makeUser());
    expect(await screen.findByText('network@zeroout.ai')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /logout probe/i }));
    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    expect(window.localStorage.getItem('zeroout_user')).toBeNull();
  });

  it('useAuth outside the provider throws', () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    expect(() => render(<Probe />)).toThrow('useAuth must be used inside AuthProvider');
    errSpy.mockRestore();
  });
});
