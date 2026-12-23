"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, ChevronRight, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Avatar } from "@/components/avatar";
import { STATE_ORDER, STATES, stateCount, StateDot } from "@/components/live";
import { LoadState } from "@/components/load-state";
import { ProportionBar } from "@/components/proportions";
import { PageHeader, Panel } from "@/components/ui/panel";
import {
  api,
  type AuditLog,
  type Device,
  type Employee,
  type Live,
  type LivePerson,
  type OrgSettings,
  type Page,
  type Schemas,
} from "@/lib/api";
import { actorOf, describeAction, formatDateTime, formatDay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { formatDuration, today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";
import { RecentDays } from "./recent-days";

export default function OverviewPage() {
  const { org, can } = useSession();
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

  if (portalOnly) return null;
  const people = employees.data?.total;
  const facts = [
    formatDay(today()),
    people !== undefined && `${people} ${people === 1 ? "employee" : "employees"}`,
    settings.data && `days and reports in ${settings.data.timezone}`,
  ];
  return (
    <>
      <PageHeader title={org.organization_name} description={facts.filter(Boolean).join(" · ")} />
      <div className="grid grid-cols-1 gap-6">
        {people !== undefined && can("employees.manage") && can("devices.read") && (
          <FirstSteps hasPeople={people > 0} />
        )}
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          {can("activity.read") && <LiveNow />}
          {can("attendance.read") && <Today />}
        </div>
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          {can("attendance.read") && (
            <div className="xl:col-span-2">
              <RecentDays />
            </div>
          )}
          {can("audit.read") && <RecentChanges timezone={settings.data?.timezone} />}
        </div>
      </div>
    </>
  );
}

function Card(props: {
  title: string;
  link?: { href: string; label: string };
  className?: string;
  children: ReactNode;
}) {
  return (
    <Panel className={cn("flex flex-col p-5 sm:p-6", props.className)}>
      <div className="mb-5 flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">{props.title}</h2>
        {props.link && (
          <Link href={props.link.href} className="link text-sm">
            {props.link.label}
          </Link>
        )}
      </div>
      {props.children}
    </Panel>
  );
}

const STATE_COLOR: Record<LivePerson["state"], string> = {
  active: "bg-mark-active",
  break: "bg-mark-break",
  idle: "bg-mark-idle",
  connected: "bg-ink/20",
  offline: "bg-ink/10",
};

/** How many people are active, idle and so on, and computers that need attention. */
function LiveNow() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const live = useQuery({
    queryKey: [orgId, "live", "counts"],
    queryFn: () => api<Live>("/live", { orgId, query: { page_size: 6 } }),
    refetchInterval: 30_000,
  });
  const troubled = useQuery({
    queryKey: [orgId, "devices", "problems"],
    queryFn: () =>
      api<Page<Device>>("/devices", { orgId, query: { status: "problems", page_size: 1 } }),
    enabled: can("devices.read"),
  });
  return (
    <Card
      title="Now"
      link={{ href: "/app/live", label: "Open the live page" }}
      className="xl:col-span-2"
    >
      <LoadState query={live}>
        {(data) => (
          <>
            <ProportionBar
              parts={STATE_ORDER.map((state) => ({
                label: STATES[state].label,
                count: stateCount(data.counts, state),
                color: STATE_COLOR[state],
              }))}
            />
            <dl className="mt-4 grid grid-cols-2 gap-x-5 gap-y-4 sm:flex sm:justify-between">
              {STATE_ORDER.map((state) => (
                <div key={state} className="flex flex-col-reverse justify-end">
                  <dt className="flex items-center gap-2 whitespace-nowrap text-sm text-muted">
                    <StateDot state={state} />
                    {STATES[state].label}
                  </dt>
                  <dd className="text-3xl font-semibold tracking-tight tabular-nums">
                    {stateCount(data.counts, state)}
                  </dd>
                </div>
              ))}
            </dl>
            {data.items.length > 0 && (
              <ul className="mt-6 grid gap-x-8 border-t border-line pt-3 sm:grid-cols-2">
                {data.items.map((person) => (
                  <li key={person.employee_id} className="flex min-w-0 items-center gap-3 py-2">
                    <Avatar name={person.employee_name} size="sm" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{person.employee_name}</span>
                      <span className="block truncate text-sm text-muted">
                        {person.program ?? person.website ?? person.team_name}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2 text-sm text-muted">
                      <StateDot state={person.state} />
                      {STATES[person.state].label}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </LoadState>
      {!!troubled.data?.total && (
        <p className="mt-4 flex items-center gap-3 rounded-lg bg-warn-soft px-4 py-2.5 text-sm text-warn">
          <TriangleAlert className="size-4 shrink-0" aria-hidden />
          <span>
            {troubled.data.total === 1
              ? "1 computer reports"
              : `${troubled.data.total} computers report`}{" "}
            a problem.{" "}
            <Link href="/app/devices?status=problems" className="font-medium underline">
              See which
            </Link>
          </span>
        </p>
      )}
    </Card>
  );
}

function Today() {
  const summary = useOrgQuery<Schemas["AttendanceSummary"]>("/attendance/summary", {
    day: today(),
    team_id: "",
  });
  return (
    <Card title="Today" link={{ href: "/app/attendance", label: "Open attendance" }}>
      <LoadState query={summary}>
        {(data) => {
          const parts = [
            { label: "Present", count: data.present, color: "bg-mark-active" },
            { label: "Not in yet", count: data.expected, color: "bg-ink/15" },
            { label: "Absent", count: data.absent, color: "bg-mark-absent" },
            { label: "On leave", count: data.leave, color: "bg-mark-break" },
          ];
          const planned = data.present + data.expected + data.absent;
          return (
            <>
              <p className="flex items-baseline gap-2">
                <span className="text-5xl font-semibold tracking-tight tabular-nums">
                  {data.present}
                </span>
                <span className="text-muted">of {planned} at work</span>
              </p>
              <ProportionBar parts={parts} className="mt-4" />
              <dl className="mb-6 mt-5 grid gap-3">
                {parts.map((part) => (
                  <div key={part.label} className="flex items-center gap-2.5">
                    <dt className="flex flex-1 items-center gap-2.5 text-muted">
                      <span aria-hidden className={cn("size-2.5 rounded-full", part.color)} />
                      {part.label}
                    </dt>
                    <dd className="font-medium tabular-nums">{part.count}</dd>
                  </div>
                ))}
              </dl>
              <dl className="mt-auto grid grid-cols-3 gap-3 border-t border-line pt-4 text-sm">
                {[
                  ["Late", data.late],
                  [
                    "Active each",
                    data.present ? formatDuration(data.active_seconds / data.present) : "–",
                  ],
                  [
                    "Idle each",
                    data.present ? formatDuration(data.idle_seconds / data.present) : "–",
                  ],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-muted">{label}</dt>
                    <dd className="mt-0.5 text-base font-semibold tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
            </>
          );
        }}
      </LoadState>
    </Card>
  );
}

function RecentChanges({ timezone }: { timezone?: string }) {
  const orgId = useSession().org.organization_id;
  const recent = useQuery({
    queryKey: [orgId, "audit", "recent"],
    queryFn: () => api<Page<AuditLog>>("/audit-logs", { orgId, query: { page_size: 6 } }),
  });
  return (
    <Card title="Recent changes" link={{ href: "/app/audit", label: "Open the audit log" }}>
      <LoadState query={recent}>
        {(data) => (
          <ul className="-my-2">
            {data.items.map((entry) => (
              <li key={entry.id} className="flex gap-3 py-2.5">
                <Avatar name={actorOf(entry)} size="sm" />
                <div className="min-w-0">
                  <p className="leading-snug">{describeAction(entry.action)}</p>
                  <p className="text-sm text-muted">
                    {actorOf(entry)},{" "}
                    <time dateTime={entry.created_at} className="tabular-nums">
                      {formatDateTime(entry.created_at, timezone)}
                    </time>
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </LoadState>
    </Card>
  );
}

/** The way from an empty organization to the first recorded day. It goes away once that is done. */
function FirstSteps({ hasPeople }: { hasPeople: boolean }) {
  const devices = useOrgQuery<Page<Device>>("/devices", { page_size: 1 });
  if (!devices.data || (hasPeople && devices.data.total > 0)) return null;
  const steps = [
    {
      href: "/app/employees",
      title: "Add your people",
      text: "Each person gets an invitation and chooses their own password.",
      done: hasPeople,
    },
    {
      href: "/app/policies",
      title: "Choose what is recorded",
      text: "Everything you leave off stays off, and people read the list first.",
      done: false,
    },
    {
      href: "/app/devices",
      title: "Link the first PC",
      text: "The employee accepts on their own screen before anything starts.",
      done: devices.data.total > 0,
    },
  ];
  return (
    <section aria-label="First steps" className="rounded-xl bg-deep p-5 text-white sm:p-6">
      <h2 className="text-lg font-semibold tracking-tight">Three steps to your first day</h2>
      <ol className="mt-4 grid gap-3 lg:grid-cols-3">
        {steps.map((step, index) => (
          <li key={step.href}>
            <Link
              href={step.href}
              className="group flex h-full gap-3 rounded-lg bg-deep-raised p-4 transition-colors hover:bg-deep-line focus-visible:outline-deep-accent"
            >
              <span className="grid size-7 shrink-0 place-items-center rounded-full bg-deep-accent text-sm font-semibold text-deep">
                {step.done ? <Check className="size-4" aria-hidden /> : index + 1}
              </span>
              <span className="flex-1">
                <span className="font-medium">
                  {step.title}
                  {step.done && <span className="sr-only"> (done)</span>}
                </span>
                <span className="mt-0.5 block text-sm text-deep-muted">{step.text}</span>
              </span>
              <ChevronRight
                className="size-5 self-center text-deep-muted transition-transform group-hover:translate-x-0.5"
                aria-hidden
              />
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
