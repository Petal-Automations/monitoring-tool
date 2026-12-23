"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { ApiError, type Page } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Notice, Skeleton } from "./feedback";
import { Empty, Panel, tableHead } from "./panel";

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
    <Panel className="overflow-hidden">
      {outdated && (
        <div className="p-3">
          <Notice tone="danger">{query.error?.message} What you see may be out of date.</Notice>
        </div>
      )}
      <div className="overflow-x-auto">
        <table aria-label={label} aria-busy={query.isFetching} className="w-full text-left">
          <thead className={tableHead}>
            <tr>
              {columns.map((c, i) => (
                <th key={i} scope="col" className="whitespace-nowrap px-5 py-3 font-medium">
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data?.items.map((row) => (
              <tr key={rowKey(row)} className="transition-colors hover:bg-sunken">
                {columns.map((c, i) => (
                  <td key={i} className={cn("px-5 py-3.5 align-middle", c.className)}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!data && (
        <div role="status" className="grid gap-5 px-5 py-5">
          <span className="sr-only">Loading…</span>
          {["w-3/5", "w-4/5", "w-1/2", "w-2/3"].map((width) => (
            <Skeleton key={width} className={cn("h-5", width)} />
          ))}
        </div>
      )}
      {data?.items.length === 0 && <Empty>{empty}</Empty>}
      {data && data.total > data.page_size && (
        <nav
          aria-label={`${label} pages`}
          className="flex items-center justify-between gap-3 border-t border-line px-5 py-3 text-sm"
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
