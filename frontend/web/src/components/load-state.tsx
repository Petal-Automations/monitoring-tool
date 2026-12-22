import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Button } from "./ui/button";
import { Notice } from "./ui/feedback";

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
  if (query.data === undefined) return <p role="status">Loading…</p>;
  return children(query.data);
}
