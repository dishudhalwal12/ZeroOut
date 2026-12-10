import { useState } from 'react';
import { api } from '../services/api';

/** Poll interval while a prediction job is running. */
export const PREDICTION_POLL_INTERVAL_MS = 300;
/** Maximum status polls before giving up and refreshing anyway. */
export const PREDICTION_POLL_MAX_ATTEMPTS = 100;

/**
 * Runs a prediction job (POST dispatch + /status polling) and reports the
 * refreshed pair count. Throws via the caller's error handling on failure.
 */
export function usePredictionJobPoller(): {
  running: boolean;
  runPredictionJob: (refetchCount: () => Promise<number>) => Promise<number>;
} {
  const [running, setRunning] = useState(false);

  const runPredictionJob = async (refetchCount: () => Promise<number>): Promise<number> => {
    setRunning(true);
    try {
      // Async dispatch: POST returns 202 + job_id; poll /status until done.
      await api.post('/api/predictions/run', {});
      for (let attempt = 0; attempt < PREDICTION_POLL_MAX_ATTEMPTS; attempt += 1) {
        const statusRes = await api.get('/api/predictions/status');
        const status = statusRes.data?.status as string | undefined;
        const isRunning = statusRes.data?.is_running as boolean | undefined;
        if (status !== 'running' && status !== 'retrying' && !isRunning) break;
        await new Promise((resolve) => setTimeout(resolve, PREDICTION_POLL_INTERVAL_MS));
      }
      return await refetchCount();
    } finally {
      setRunning(false);
    }
  };

  return { running, runPredictionJob };
}
