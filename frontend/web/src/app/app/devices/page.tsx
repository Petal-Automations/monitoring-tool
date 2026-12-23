"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useDeferredValue, useState } from "react";

import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type Device, type Page } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { DeviceDialog, ISSUES } from "./device-dialog";
import { LinkDialog } from "./link-dialog";

const STATUS: Record<Device["status"], string> = {
  online: "Connected",
  offline: "Not connected",
  revoked: "Revoked",
};

export default function DevicesPage() {
  return (
    <RequirePermission permission="devices.read">
      <Suspense>
        <Devices />
      </Suspense>
    </RequirePermission>
  );
}

function Devices() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const canManage = can("devices.manage");
  const [page, setPage] = useState(1);
  const [text, setText] = useState("");
  // The overview links here with a filter.
  const [status, setStatus] = useState(useSearchParams().get("status") ?? "");
  const [linking, setLinking] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const search = useDeferredValue(text.trim());

  const devices = useQuery({
    queryKey: [orgId, "devices", { search, status, page }],
    queryFn: () => api<Page<Device>>("/devices", { orgId, query: { page, search, status } }),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  return (
    <>
      <PageHeader
        title="Computers"
        description="Windows computers with the WorkPulse agent. The agent contacts the server every minute."
        action={
          canManage &&
          can("employees.read") && <Button onClick={() => setLinking(true)}>Add a computer</Button>
        }
      />
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <TextField
          label="Search"
          type="search"
          placeholder="Employee or computer"
          maxLength={100}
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
          <option value="">All linked computers</option>
          {Object.entries(STATUS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
          <option value="problems">With a problem</option>
        </SelectField>
      </div>
      <DataTable
        label="Computers"
        query={devices}
        rowKey={(d) => d.id}
        onPage={setPage}
        empty={
          search || status
            ? "No computer matches these filters."
            : "No computer is linked yet. Choose “Add a computer” to get the agent file for an employee."
        }
        columns={[
          {
            header: "Employee",
            cell: (d) => (
              <>
                <span className="font-medium">{d.employee_name}</span>
                <span className="block text-sm text-muted">{d.name}</span>
              </>
            ),
          },
          {
            header: "Status",
            cell: (d) => (
              <span className="flex flex-wrap gap-1.5">
                <Badge tone={d.status === "online" ? "brand" : "plain"}>{STATUS[d.status]}</Badge>
                {d.issues.map((issue) => (
                  <Badge key={issue} tone="plain">
                    {ISSUES[issue].title}
                  </Badge>
                ))}
              </span>
            ),
          },
          {
            header: "Last contact",
            cell: (d) => formatDateTime(d.last_seen_at),
            className: "tabular-nums",
          },
          {
            header: "Agent",
            cell: (d) => (
              <>
                {d.agent_version}
                <span className="block text-sm text-muted">{d.os_version}</span>
              </>
            ),
          },
          {
            header: "",
            className: "text-right",
            cell: (d) => (
              <Button
                size="sm"
                variant="secondary"
                aria-label={`Details of ${d.name}, ${d.employee_name}`}
                onClick={() => setOpen(d.id)}
              >
                Details
              </Button>
            ),
          },
        ]}
      />
      {linking && <LinkDialog onClose={() => setLinking(false)} />}
      {open && <DeviceDialog id={open} canManage={canManage} onClose={() => setOpen(null)} />}
    </>
  );
}
