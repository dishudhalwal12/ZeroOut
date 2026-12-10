import { AxiosHeaders, type AxiosResponse } from 'axios';
import type { User } from '../contexts/AuthContext';

/** Typed axios-response factory: replaces unsafe never-type mock casts. */
export function mockApiResponse<T>(data: T): AxiosResponse<T> {
  return {
    data,
    status: 200,
    statusText: 'OK',
    headers: {},
    config: { headers: new AxiosHeaders() },
  };
}

export function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: 1,
    full_name: 'Network Command Lead',
    email: 'network@zeroout.ai',
    role: 'Network Administrator',
    facility_id: null,
    is_active: true,
    ...overrides,
  };
}

/** Seed the (non-sensitive) cached profile AuthProvider paints from. */
export function setSessionUser(user: User = makeUser()): void {
  window.localStorage.setItem('zeroout_user', JSON.stringify(user));
}
