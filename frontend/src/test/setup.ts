import '@testing-library/jest-dom';
import React from 'react';
import { vi } from 'vitest';

// jsdom reports 0x0 for chart containers, which makes Recharts log
// "width(0) and height(0) ... should be greater than 0" on every render.
// Pin ResponsiveContainer to a fixed 600x400 box (cloning the chart child
// with explicit dimensions) so chart tests render real SVG and stay silent.
vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>();
  const ResponsiveContainer = ({ children }: { children: React.ReactNode }) => {
    const child = React.Children.only(children) as React.ReactElement<{
      width: number;
      height: number;
    }>;
    return React.createElement(
      'div',
      { style: { width: 600, height: 400 } },
      React.cloneElement(child, { width: 600, height: 400 }),
    );
  };
  return { ...actual, ResponsiveContainer };
});

const store: Record<string, string> = {};
Object.defineProperty(window, 'localStorage', {
  value: {
    getItem: (k: string) => (k in store ? store[k] : null),
    setItem: (k: string, v: string) => {
      store[k] = String(v);
    },
    removeItem: (k: string) => {
      delete store[k];
    },
    clear: () => {
      Object.keys(store).forEach((k) => delete store[k]);
    },
  },
  writable: true,
});

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}
