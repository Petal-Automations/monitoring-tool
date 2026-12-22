"use client";

import Link from "next/link";
import { useState } from "react";

import { DataTable } from "@/components/ui/data-table";
import { SelectField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import type { Page, Schemas } from "@/lib/api";
import { describeDetails, formatDateTime } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { usePlatformQuery } from "@/lib/use-platform";
import { describePlatformAction, PLATFORM_ACTIONS } from "../labels";

/** Prices are stored in the smallest unit of the currency. */
function readable({ amount, currency, ...details }: Schemas["ActionOut"]["details"]) {
  const show = (value: unknown) =>
    typeof value === "number" ? formatMoney(value, String(currency)) : null;
  if (!amount || typeof amount !== "object") return details;
  const { from, to } = amount as { from?: unknown; to?: unknown };
  return { price: { from: show(from), to: show(to) }, ...details };
}

export default function HistoryPage() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const rows = usePlatformQuery<Page<Schemas["ActionOut"]>>("/audit-logs", { page, action });
  return (
    <>
      <PageHeader
        title="History"
        description="What the staff of the platform did. Nobody can change it here."
      />
      <div className="mb-5 max-w-xs">
        <SelectField
          label="Action"
          value={action}
          onChange={(event) => {
            setAction(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All actions</option>
          {PLATFORM_ACTIONS.map((a) => (
            <option key={a} value={a}>
              {describePlatformAction(a)}
            </option>
          ))}
        </SelectField>
      </div>
      <DataTable
        label="History"
        query={rows}
        rowKey={(row) => row.id}
        onPage={setPage}
        empty="Nothing matches this filter."
        columns={[
          {
            header: "When",
            className: "whitespace-nowrap tabular-nums text-muted",
            cell: (row) => formatDateTime(row.created_at),
          },
          {
            header: "Who",
            className: "whitespace-nowrap font-medium",
            cell: (row) => row.actor_name ?? "On the server",
          },
          {
            header: "What",
            cell: (row) => (
              <>
                {describePlatformAction(row.action)}
                {row.target_type === "plan" && `: ${row.target_id}`}
                {row.reason && <span className="block text-sm">Reason: {row.reason}</span>}
                {describeDetails(readable(row.details)).map((line) => (
                  <span key={line} className="block text-sm text-muted [overflow-wrap:anywhere]">
                    {line}
                  </span>
                ))}
              </>
            ),
          },
          {
            header: "About",
            cell: (row) =>
              row.organization_id && (
                <Link
                  className="text-brand hover:underline"
                  href={`/platform/organizations/details?id=${row.organization_id}`}
                >
                  Organization
                </Link>
              ),
          },
        ]}
      />
    </>
  );
}
