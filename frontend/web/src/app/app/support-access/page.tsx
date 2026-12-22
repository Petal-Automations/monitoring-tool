"use client";

import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { supportStatus } from "@/components/support-status";
import { Button } from "@/components/ui/button";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { SupportAccess } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useOrgAction, useOrgQuery } from "@/lib/use-org";

export default function SupportAccessPage() {
  return (
    <RequirePermission permission="support.manage">
      <SupportAccessList />
    </RequirePermission>
  );
}

function SupportAccessList() {
  const list = useOrgQuery<SupportAccess[]>("/support-access");
  return (
    <>
      <PageHeader
        title="Support access"
        description="WorkPulse staff can look into your organization only after you allow it here, and only for the time that you see."
      />
      <Panel className="mb-6 p-5">
        <h2 className="font-semibold">What they can see</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-muted">
          <li>
            How things are set up: settings, roles, members, employees, computers, monitoring
            policies and the subscription.
          </li>
          <li>
            Not the work of your employees: no attendance, activity, screenshots, reports or AI
            summaries.
          </li>
          <li>They cannot change anything, and your audit log lists each page that they open.</li>
        </ul>
      </Panel>
      <LoadState query={list}>
        {(rows) =>
          rows.length === 0 ? (
            <Panel className="px-5 py-10 text-center text-muted">
              Nobody has asked for access.
            </Panel>
          ) : (
            <Panel aria-label="Requests">
              <ul className="divide-y divide-line">
                {rows.map((row) => (
                  <Request key={row.id} row={row} />
                ))}
              </ul>
            </Panel>
          )
        }
      </LoadState>
    </>
  );
}

function Request({ row }: { row: SupportAccess }) {
  const answer = useOrgAction();
  const send = (choice: "allow" | "end", message: string) =>
    answer.mutate({
      method: "POST",
      path: `/support-access/${row.id}`,
      body: { answer: choice },
      message,
    });
  const hours = `${row.hours} ${row.hours === 1 ? "hour" : "hours"}`;
  return (
    <li className="flex flex-wrap items-start gap-x-6 gap-y-3 px-5 py-4">
      <div className="min-w-56 flex-1 [overflow-wrap:anywhere]">
        <p className="font-medium">{row.reason}</p>
        <p className="mt-0.5 text-sm text-muted">
          {row.requested_by}, WorkPulse staff, asked on {formatDateTime(row.created_at)} for {hours}
        </p>
        <p className="mt-0.5 text-sm" role="status">
          {supportStatus(row)}
        </p>
      </div>
      {row.status === "waiting" && (
        <div className="flex gap-2">
          <Button
            size="sm"
            disabled={answer.isPending}
            onClick={() => send("allow", `Access is open for ${hours}`)}
          >
            Allow for {hours}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={answer.isPending}
            onClick={() => send("end", "Request refused")}
          >
            Refuse
          </Button>
        </div>
      )}
      {row.status === "open" && (
        <Button
          size="sm"
          variant="danger"
          disabled={answer.isPending}
          onClick={() => send("end", "Access ended")}
        >
          End access now
        </Button>
      )}
    </li>
  );
}
