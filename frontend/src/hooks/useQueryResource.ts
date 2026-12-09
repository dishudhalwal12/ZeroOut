import { useContext } from 'react';
import { QueryClient, QueryClientContext, useQuery } from '@tanstack/react-query';

/**
 * Abortable, cached data hook built on TanStack Query.
 *
 * Page fetches pass the query's AbortSignal through to axios so in-flight
 * requests are cancelled on unmount/key change, identical requests are
 * deduplicated by react-query, and mutations invalidate via `invalidate()`.
 * When no QueryClientProvider is present (isolated component tests) a
 * shared fallback client is used so the hook never throws.
 */
const fallbackClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 0 } },
});

export function createAppQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  });
}

export function useQueryResource<T>(
  queryKey: readonly unknown[],
  fetcher: (signal: AbortSignal) => Promise<T>,
  options?: { enabled?: boolean },
) {
  const contextClient = useContext(QueryClientContext);
  const client = contextClient ?? fallbackClient;
  const query = useQuery(
    {
      queryKey,
      queryFn: ({ signal }) => fetcher(signal),
      enabled: options?.enabled ?? true,
      staleTime: 0,
    },
    client,
  );
  const invalidate = () => client.invalidateQueries({ queryKey });
  return { ...query, queryClient: client, invalidate };
}
