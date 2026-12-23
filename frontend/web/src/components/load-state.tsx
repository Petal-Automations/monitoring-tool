import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Button } from "./ui/button";
import { Notice, Skeleton } from "./ui/feedback";

/** Loading and error states for a query, then its content. */
export function LoadState<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.isError) {
    return (
      <div className="grid justify-items-start gap-3">
        <Notice tone="danger">{query.error.message}</Notice>
        <Button variant="secondary" onClick={() => query.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  if (query.data === undefined) {
    return (
      <div role="status" className="grid gap-3 py-1">
        <span className="sr-only">Loading…</span>
        <Skeleton className="h-5 w-2/5" />
        <Skeleton className="h-5 w-4/5" />
        <Skeleton className="h-5 w-3/5" />
      </div>
    );
  }
  return children(query.data);
}
