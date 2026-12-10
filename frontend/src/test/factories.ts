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

/** In-memory session user recorded for the next AuthProvider mount (no Web Storage). */
let memorySessionUser: User | null = null;

/** Record the session user the next rendered AuthProvider should start with. */
export function setSessionUser(user: User = makeUser()): void {
  memorySessionUser = user;
}

/** The session user recorded via setSessionUser (or null when none was set). */
export function peekSessionUser(): User | null {
  return memorySessionUser;
}
