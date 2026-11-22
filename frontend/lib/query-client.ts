import { QueryClient } from "@tanstack/react-query";

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Long enough that a back-navigation doesn't refetch, short enough that a screen left open stays current.
        staleTime: 15_000,
        retry: (count, error) => count < 1 && !(error instanceof Error && "status" in error && Number((error as { status: number }).status) < 500),
        refetchOnWindowFocus: true,
      },
    },
  });
}
