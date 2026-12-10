import React, { act } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { AuthProvider, useAuth } from '../contexts/AuthContext';

import { api } from '../services/api';
import { makeUser, mockApiResponse, setSessionUser } from './factories';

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
