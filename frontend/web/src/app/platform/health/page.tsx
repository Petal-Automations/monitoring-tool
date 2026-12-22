"use client";

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { LoadState } from "@/components/load-state";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

type Health = Schemas["Health"];

const PARTS: Record<Health["parts"][number]["name"], string> = {
  database: "Database",
  redis: "Redis",
  storage: "File storage",
};
const PART_STATUS: Record<Health["parts"][number]["status"], string> = {
  ok: "Works",
  unavailable: "Not reachable",
  not_set_up: "Not set up",
};
const JOBS: Record<string, string> = {
  "maintenance.purge_expired_credentials": "Delete old sessions and links",
  "maintenance.purge_screenshots": "Delete screenshots after their time",
  "maintenance.purge_reports": "Delete reports after their time",
  "maintenance.purge_insights": "Delete AI texts after their time",
  "maintenance.purge_notifications": "Delete old notifications",
  "maintenance.purge_recorded_data": "Delete activity and attendance after their time",
  "maintenance.erase": "Delete former employees and organizations",
  "billing.reconcile": "Compare subscriptions with the payment provider",
  "billing.record_usage": "Count employees and storage",
  "notifications.send_waiting": "Send waiting emails",
  "notifications.check": "Look for computers and subscriptions with a problem",
  "notifications.attendance": "Summarize attendance in the morning",
  "schedules.run": "Start scheduled reports",
};
const JOB_STATUS: Record<Health["jobs"][number]["status"], string> = {
  ok: "Works",
  late: "Late",
  failed: "Failed",
  never: "Has not run yet",
};

export default function HealthPage() {
  const health = useQuery({
    queryKey: ["platform", "/system-health"],
    queryFn: () => api<Health>("/admin/system-health"),
    refetchInterval: 30_000,
  });
  return (
    <>
      <PageHeader
        title="System health"
        description="Checked when you open this page, and every 30 seconds after that."
      />
      <LoadState query={health}>{(found) => <Details found={found} />}</LoadState>
    </>
  );
}

function Details({ found }: { found: Health }) {
  const settings: [string, ReactNode][] = [
    ["Release", found.release],
    ["Environment", found.environment],
    ["AI provider", found.ai_provider ?? "Not set up"],
    ["Payment provider", found.billing_provider ?? "Not set up"],
    ["Trial", `${found.trial_days} days`],
  ];
  return (
    <div className="grid grid-cols-1 gap-8">
      <Table
        title="Parts"
        head={["Part", "Status", "Answer"]}
        rows={found.parts.map((part) => ({
          key: part.name,
          bad: part.status === "unavailable",
          cells: [
            PARTS[part.name],
            PART_STATUS[part.status],
            part.milliseconds === null ? "" : `${Math.round(part.milliseconds)} ms`,
          ],
        }))}
      />
      <Table
        title="Waiting work"
        head={["What", "Count"]}
        rows={[
          ...found.queues.map((queue) => ({
            key: queue.name,
            bad: queue.waiting > 100,
            cells: [`Jobs in the queue "${queue.name}"`, queue.waiting],
          })),
          { key: "email", bad: false, cells: ["Emails that wait", found.waiting_emails] },
          {
            key: "failed",
            bad: found.failed_emails > 0,
            cells: ["Emails that were given up", found.failed_emails],
          },
          {
            key: "payments",
            bad: false,
            cells: ["Messages of the payment provider that wait", found.waiting_payments],
          },
        ]}
      />
      <Table
        title="Regular jobs"
        head={["Job", "Status", "Last success"]}
        rows={found.jobs.map((job) => ({
          key: job.name,
          bad: job.status === "failed" || job.status === "late",
          cells: [
            JOBS[job.name] ?? job.name,
            job.error && job.status !== "ok"
              ? `${JOB_STATUS[job.status]} (${job.error})`
              : JOB_STATUS[job.status],
            job.succeeded_at ? formatDateTime(job.succeeded_at) : "Never",
          ],
        }))}
      />
      <Table
        title="Setup"
        note="Changed in the configuration of the server, not here."
        head={["Setting", "Value"]}
        rows={settings.map(([name, value]) => ({ key: name, bad: false, cells: [name, value] }))}
      />
    </div>
  );
}

type Row = { key: string; bad: boolean; cells: ReactNode[] };

function Table({
  title,
  note,
  head,
  rows,
}: {
  title: string;
  note?: string;
  head: string[];
  rows: Row[];
}) {
  return (
    <section aria-label={title}>
      <h2 className="text-lg font-semibold">{title}</h2>
      {note && <p className="mt-1 text-muted">{note}</p>}
      <Panel className="mt-3 overflow-x-auto">
        <table className="w-full text-left" aria-label={title}>
          <thead className="border-b border-line text-sm text-muted">
            <tr>
              {head.map((h) => (
                <th key={h} scope="col" className="px-5 py-3 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((row) => (
              <tr key={row.key}>
                {row.cells.map((cell, i) => (
                  <td
                    key={i}
                    className={cn(
                      "px-5 py-3 tabular-nums",
                      i > 0 && row.bad && "font-medium text-danger",
                    )}
                  >
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}
