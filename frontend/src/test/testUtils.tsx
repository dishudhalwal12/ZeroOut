import React from 'react';
import { act, render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider, type User } from '../contexts/AuthContext';
import { makeUser, peekSessionUser, setSessionUser } from './factories';

export { peekSessionUser, setSessionUser };

/** Test Admin-shaped session (admin@zeroout.ai) with the given role. */
export function sessionUserForRole(role = 'System Administrator'): User {
  return makeUser({ full_name: 'Test Admin', email: 'admin@zeroout.ai', role });
}

/** Set the session user from a role using the Test Admin profile shape. */
export function setSession(role = 'System Administrator'): void {
  setSessionUser(sessionUserForRole(role));
}

/** Set the session user using the Network Command Lead profile shape. */
export function setNetworkSession(): void {
  setSessionUser(makeUser());
}

/** Render a page inside AuthProvider+MemoryRouter with the recorded session user. */
export async function renderPage(page: React.ReactElement, user?: User) {
  let utils!: ReturnType<typeof render>;
  const initialUser = user ?? peekSessionUser() ?? makeUser();
  await act(async () => {
    utils = render(
      <AuthProvider initialUser={initialUser}>
        <MemoryRouter>{page}</MemoryRouter>
      </AuthProvider>
    );
  });
  return utils;
}
