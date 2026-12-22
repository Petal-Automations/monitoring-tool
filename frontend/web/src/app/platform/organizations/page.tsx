"use client";

import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { Badge } from "@/components/ui/feedback";
import { DataTable } from "@/components/ui/data-table";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import type { Page, Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatStorage } from "@/lib/money";
import { usePlatformQuery } from "@/lib/use-platform";
import { describeState } from "../labels";

export default function OrganizationsPage() {
  const [text, setText] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const search = useDeferredValue(text.trim());
  const rows = usePlatformQuery<Page<Schemas["AdminOrganization"]>>("/organizations", {
    search,
    status,
    page,
  });
  return (
    <>
      <PageHeader title="Organizations" description="Newest first." />
      <div className="mb-5 grid gap-4 sm:max-w-xl sm:grid-cols-2">
        <TextField
          label="Search by name"
          type="search"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setPage(1);
          }}
        />
        <SelectField
          label="Status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All</option>
          <option value="active">Active</option>
          <option value="suspended">Suspended</option>
        </SelectField>
      </div>
      <DataTable
        label="Organizations"
        query={rows}
        rowKey={(row) => row.id}
        onPage={setPage}
        empty="No organization matches."
        columns={[
          {
            header: "Name",
            cell: (row) => (
              <>
                <Link
                  className="font-medium text-brand hover:underline"
                  href={`/platform/organizations/details?id=${row.id}`}
                >
                  {row.name}
                </Link>{" "}
                {row.status === "suspended" && <Badge>Suspended</Badge>}
              </>
            ),
          },
          {
            header: "Plan",
            cell: (row) => (
              <>
                {row.plan.plan_name ?? "None"}
                <span className="block text-sm text-muted">{describeState(row.plan)}</span>
              </>
            ),
          },
          { header: "Employees", className: "tabular-nums", cell: (row) => row.employees },
          { header: "Computers", className: "tabular-nums", cell: (row) => row.devices },
          {
            header: "Storage",
            className: "whitespace-nowrap tabular-nums",
            cell: (row) => formatStorage(row.storage_bytes),
          },
          {
            header: "Last contact",
            className: "whitespace-nowrap tabular-nums text-muted",
            cell: (row) => (row.last_contact ? formatDateTime(row.last_contact) : "Never"),
          },
        ]}
      />
    </>
  );
}
