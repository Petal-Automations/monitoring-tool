"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { ApiError, type Page } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Notice } from "./feedback";
import { Panel } from "./panel";

type Column<T> = { header: string; cell: (row: T) => ReactNode; className?: string };

type Props<T> = {
  label: string;
  columns: Column<T>[];
  query: UseQueryResult<Page<T>>;
  rowKey: (row: T) => string;
  empty: ReactNode;
  onPage: (page: number) => void;
};

/** Table for a paginated endpoint, with its loading, error and empty states. */
export function DataTable<T>({ label, columns, query, rowKey, empty, onPage }: Props<T>) {
  // What was loaded before stays, with a warning, while the server cannot be reached.
  const outdated =
    query.isRefetchError &&
    query.error instanceof ApiError &&
    (query.error.status === 0 || query.error.status >= 500);
  if (query.isError && !outdated) {
    return (
      <div className="grid justify-items-start gap-3">
        <Notice tone="danger">{query.error.message}</Notice>
        <Button variant="secondary" onClick={() => query.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  const data = query.data;
  const lastPage = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const first = data ? (data.page - 1) * data.page_size + 1 : 0;

  return (
    <Panel>
      {outdated && (
        <div className="p-3">
          <Notice tone="danger">{query.error?.message} What you see may be out of date.</Notice>
        </div>
      )}
      <div className="overflow-x-auto">
        <table aria-label={label} aria-busy={query.isFetching} className="w-full text-left">
          <thead className="border-b border-line text-sm text-muted">
            <tr>
              {columns.map((c, i) => (
                <th key={i} scope="col" className="whitespace-nowrap px-4 py-3 font-medium">
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data?.items.map((row) => (
              <tr key={rowKey(row)}>
                {columns.map((c, i) => (
                  <td key={i} className={cn("px-4 py-3 align-top", c.className)}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!data && (
        <p role="status" className="px-4 py-10 text-center text-muted">
          Loading…
        </p>
      )}
      {data?.items.length === 0 && <div className="px-4 py-10 text-center text-muted">{empty}</div>}
      {data && data.total > data.page_size && (
        <nav
          aria-label={`${label} pages`}
          className="flex items-center justify-between gap-3 border-t border-line px-4 py-3 text-sm"
        >
          <span className="tabular-nums text-muted">
            {first} to {first + data.items.length - 1} of {data.total}
          </span>
          <span className="flex gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={data.page <= 1}
              onClick={() => onPage(data.page - 1)}
            >
              Previous
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={data.page >= lastPage}
              onClick={() => onPage(data.page + 1)}
            >
              Next
            </Button>
          </span>
        </nav>
      )}
    </Panel>
  );
}
