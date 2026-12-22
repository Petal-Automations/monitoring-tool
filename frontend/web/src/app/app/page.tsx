"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AttendanceSummary } from "@/components/attendance";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type AuditLog, type Employee, type OrgSettings, type Page } from "@/lib/api";
import { describeAction, formatDateTime } from "@/lib/format";
import { today } from "@/lib/time";
import { useSession } from "@/lib/session";

export default function OverviewPage() {
  const { user, org, can } = useSession();
  const router = useRouter();
  const orgId = org.organization_id;
  const portalOnly = org.employee_id !== null && !can("employees.read") && !can("members.read");
  useEffect(() => {
    if (portalOnly) router.replace("/app/me");
  }, [portalOnly, router]);
  const employees = useQuery({
    queryKey: [orgId, "employees", "count"],
    queryFn: () => api<Page<Employee>>("/employees", { orgId, query: { page_size: 1 } }),
    enabled: can("employees.read"),
  });
  const settings = useQuery({
    queryKey: [orgId, "settings"],
    queryFn: () => api<OrgSettings>(`/organizations/${orgId}/settings`),
    enabled: can("organization.read"),
  });
  const recent = useQuery({
    queryKey: [orgId, "audit", "recent"],
    queryFn: () => api<Page<AuditLog>>("/audit-logs", { orgId, query: { page_size: 6 } }),
    enabled: can("audit.read"),
  });

  const facts: [string, string | number | undefined, boolean][] = [
    ["Employees", employees.data?.total, employees.isError],
    ["Your role", org.role_name, false],
    ["Reporting time zone", settings.data?.timezone, settings.isError],
  ];

  if (portalOnly) return null;
  return (
    <>
      <PageHeader title={org.organization_name} description={`Signed in as ${user.email}`} />
      <Panel>
        <dl className="grid divide-y divide-line sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          {facts
            .filter(([label]) => label !== "Employees" || can("employees.read"))
            .map(([label, value, failed]) => (
              <div key={label} className="px-5 py-4">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="mt-1 text-xl font-semibold tabular-nums">
                  {failed ? "Unavailable" : (value ?? "…")}
                </dd>
              </div>
            ))}
        </dl>
      </Panel>

      {can("attendance.read") && (
        <section className="mt-9">
          <div className="mb-3 flex items-baseline justify-between gap-3">
            <h2 className="text-lg font-semibold">Today</h2>
            <Link href="/app/attendance" className="text-sm text-brand underline">
              Open attendance
            </Link>
          </div>
          <AttendanceSummary day={today()} />
        </section>
      )}

      {can("audit.read") && (
        <section className="mt-9">
          <div className="mb-3 flex items-baseline justify-between gap-3">
            <h2 className="text-lg font-semibold">Recent changes</h2>
            <Link href="/app/audit" className="text-sm text-brand underline">
              Open the audit log
            </Link>
          </div>
          <Panel>
            {recent.isError ? (
              <p role="alert" className="px-5 py-4 text-danger">
                {recent.error.message}
              </p>
            ) : (
              <ul className="divide-y divide-line">
                {recent.data?.items.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-3"
                  >
                    <span>
                      <span className="font-medium">{entry.actor_name ?? "Deleted user"}</span>{" "}
                      <span className="text-muted">{describeAction(entry.action)}</span>
                    </span>
                    <time dateTime={entry.created_at} className="text-sm tabular-nums text-muted">
                      {formatDateTime(entry.created_at, settings.data?.timezone)}
                    </time>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </section>
      )}
    </>
  );
}
