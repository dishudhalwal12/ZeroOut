import { defineConfig } from '@playwright/test';

/**
 * Lightweight E2E harness: boots the real FastAPI backend (demo-seeded
 * SQLite, ephemeral file) and the Vite frontend dev server (proxying /api).
 * Browser binaries are installed in CI and never committed to the repo.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 240_000,
  expect: { timeout: 30_000 },
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'on-first-retry',
  },
  webServer: [
    {
      command:
        'cd backend && (test -x .venv/bin/python && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 || test -x ../.venv/bin/python && exec ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 || exec python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000)',
      url: 'http://127.0.0.1:8000/health',
      reuseExistingServer: !process.env.CI,
      timeout: 240_000,
      env: {
        DATABASE_URL: 'sqlite:///./e2e-zeroout.db',
        SECRET_KEY: 'playwright-e2e-secret-key-0123456789abcdef-XYZ!',
        ENVIRONMENT: 'development',
        ALLOW_DEMO_SEED: 'true',
      },
    },
    {
      command: 'cd frontend && npm run dev -- --host 127.0.0.1 --port 5173',
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: !process.env.CI,
      timeout: 240_000,
    },
  ],
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
});
