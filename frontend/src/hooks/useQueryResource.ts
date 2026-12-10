import { useContext, useEffect } from 'react';
import { QueryClient, QueryClientContext, keepPreviousData, useQuery } from '@tanstack/react-query';

/**
 * Abortable, cached data hook built on TanStack Query.
 *
 * Page fetches pass the query's AbortSignal through to axios so in-flight
 * requests are cancelled on unmount/key change (out-of-order responses from
 * superseded requests are discarded by react-query), identical requests are
 * deduplicated by query key, and mutations invalidate via `invalidate()` or
 * the module-level `invalidateQueryCache(prefix)`.
 *
 * The app client uses a practical 15s staleTime; the no-provider fallback
 * client (isolated component tests) uses staleTime 0 so mocks never leak
 * across tests. When no QueryClientProvider is present a shared fallback
 * client is used so the hook never throws.
 */
export const QUERY_STALE_TIME_MS = 15_000;

const fallbackClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 0 } },
});

const registeredClients = new Set<QueryClient>();

/** App-wide TanStack Query client (single cached instance). */
export function createAppQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: QUERY_STALE_TIME_MS } },
  });
}

/**
 * Invalidate cached queries (optionally only those whose first key segment
 * matches `prefix`) on every registered client. Call after every
 * create/update/delete/approve/dispatch/receive/run/reset mutation so the
 * UI never serves stale reads.
 */
/** Invalidate cached queries by key prefix after mutations. */
export function invalidateQueryCache(prefix?: string): void {
  registeredClients.add(fallbackClient);
  registeredClients.forEach((client) => {
    if (prefix) {
      void client.invalidateQueries({ queryKey: [prefix] });
    } else {
      void client.invalidateQueries();
    }
  });
}

/** Typed query hook wrapping TanStack Query with AbortSignal. */
export function useQueryResource<T>(
  queryKey: readonly unknown[],
  fetcher: (signal: AbortSignal) => Promise<T>,
  options?: { enabled?: boolean },
) {
  const contextClient = useContext(QueryClientContext);
  const client = contextClient ?? fallbackClient;

  useEffect(() => {
    registeredClients.add(client);
    return () => {
      registeredClients.delete(client);
    };
  }, [client]);

  const query = useQuery(
    {
      queryKey,
      queryFn: ({ signal }) => fetcher(signal),
      enabled: options?.enabled ?? true,
      staleTime: contextClient ? QUERY_STALE_TIME_MS : 0,
      // Keep prior data visible while a key change (filter) refetches.
      placeholderData: keepPreviousData,
    },
    client,
  );
  const invalidate = () => client.invalidateQueries({ queryKey });
  return { ...query, queryClient: client, invalidate };
}
