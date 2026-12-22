"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { RequirePermission } from "@/components/require-permission";
import { DataTable } from "@/components/ui/data-table";
import { SelectField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type AuditLog, type OrgSettings, type Page } from "@/lib/api";
import {
  AUDIT_ACTIONS,
  actorOf,
  describeAction,
  describeDetails,
  formatDateTime,
} from "@/lib/format";
import { useSession } from "@/lib/session";

export default function AuditPage() {
  return (
    <RequirePermission permission="audit.read">
      <Audit />
    </RequirePermission>
  );
}

function Audit() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const settings = useQuery({
    queryKey: [orgId, "settings"],
    queryFn: () => api<OrgSettings>(`/organizations/${orgId}/settings`),
    enabled: can("organization.read"),
  });
  const zone = settings.data?.timezone;
  const logs = useQuery({
    queryKey: [orgId, "audit", { page, action }],
    queryFn: () => api<Page<AuditLog>>("/audit-logs", { orgId, query: { page, action } }),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <PageHeader
        title="Audit log"
        description="A permanent record of changes in this organization. Nobody can edit it here."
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
          {AUDIT_ACTIONS.map((a) => (
            <option key={a} value={a}>
              {describeAction(a)}
            </option>
          ))}
        </SelectField>
      </div>
      <DataTable
        label="Audit log"
        query={logs}
        rowKey={(entry) => entry.id}
        onPage={setPage}
        empty="Nothing matches this filter."
        columns={[
          {
            header: zone ? `When (${zone})` : "When",
            className: "whitespace-nowrap tabular-nums text-muted",
            cell: (e) => formatDateTime(e.created_at, zone),
          },
          {
            header: "Who",
            className: "whitespace-nowrap font-medium",
            cell: (e) => actorOf(e),
          },
          {
            header: "What",
            cell: (e) => (
              <>
                {describeAction(e.action)}
                {describeDetails(e.details).map((line) => (
                  <span key={line} className="block text-sm text-muted [overflow-wrap:anywhere]">
                    {line}
                  </span>
                ))}
              </>
            ),
          },
          {
            header: "IP address",
            className: "tabular-nums text-muted",
            cell: (e) => e.ip_address ?? "Unknown",
          },
        ]}
      />
    </>
  );
}
