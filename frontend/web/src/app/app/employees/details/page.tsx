"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";

import { presence, StatusBadges } from "@/components/attendance";
import { Avatar } from "@/components/avatar";
import { DayField } from "@/components/day-field";
import { DayView, UsageList } from "@/components/day-view";
import { Gallery } from "@/components/gallery";
import { InFront, StateDot, STATES } from "@/components/live";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { PageHeader, Panel, tableHead } from "@/components/ui/panel";
import {
  api,
  type AttendanceDay,
  type AuditLog,
  type Device,
  type Employee,
  type Live,
  type Page,
  type ScreenshotPage,
  type Timeline,
  type UsageTotal,
} from "@/lib/api";
import { actorOf, describeAction, describeDetails, formatDateTime, formatDay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { addDays, formatDuration, formatElapsed, today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { ISSUES } from "../../devices/device-dialog";

export default function EmployeeDetailsPage() {
  return (
    <RequirePermission permission="employees.read">
      <Suspense>
        <Details />
      </Suspense>
    </RequirePermission>
  );
}

/** Everything about one person that the viewer may see. Each part has its own permission. */
function Details() {
  const { can } = useSession();
  const id = useSearchParams().get("employee") ?? "";
  const employee = useOrgQuery<Employee>(`/employees/${id}`);
  return (
    <LoadState query={employee}>
      {(person) => (
        <>
          <PageHeader
            picture={<Avatar name={person.full_name} size="lg" />}
            title={person.full_name}
            description={[person.job_title, person.team_name, person.department_name]
              .filter(Boolean)
              .join(", ")}
          />
          <div className="grid grid-cols-1 gap-9">
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <Profile person={person} />
              {can("activity.read") && person.status === "active" && <Now id={id} />}
            </div>
            {can("attendance.read") && <Day id={id} />}
            {can("attendance.read") && <TwoWeeks id={id} />}
            {can("activity.read") && <Usage id={id} />}
            {can("devices.read") && <Computers id={id} />}
            {can("audit.read") && <History id={id} />}
          </div>
        </>
      )}
    </LoadState>
  );
}

function Part(props: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section aria-label={props.title}>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">{props.title}</h2>
        {props.action}
      </div>
      {props.children}
    </section>
  );
}

function Profile({ person }: { person: Employee }) {
  const rows: [string, string | null][] = [
    ["Work email", person.work_email],
    ["Employee code", person.employee_code],
    ["Location", person.location_name],
    ["Schedule", person.schedule_name ?? "Standard of the organization"],
    ["Start date", person.hired_on && formatDay(person.hired_on)],
  ];
  return (
    <Panel className="p-5" aria-label="Profile">
      <h2 className="flex items-center gap-2 font-semibold">
        Profile {person.status !== "active" && <Badge>Inactive</Badge>}
      </h2>
      <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted">{label}</dt>
            <dd className="[overflow-wrap:anywhere]">{value || "Not set"}</dd>
          </div>
        ))}
      </dl>
      {person.erase_at && (
        <p className="mt-4 text-danger">
          All records will be deleted on {formatDateTime(person.erase_at)}.
        </p>
      )}
    </Panel>
  );
}

function Now({ id }: { id: string }) {
  const orgId = useSession().org.organization_id;
  const live = useQuery({
    queryKey: [orgId, "live", "one", id],
    queryFn: () => api<Live>("/live", { orgId, query: { employee_id: id } }),
    refetchInterval: 30_000,
  });
  return (
    <Panel className="p-5" aria-label="Right now">
      <h2 className="text-lg font-semibold tracking-tight">Right now</h2>
      <LoadState query={live}>
        {({ at, items: [person] }) =>
          person && (
            <div className="mt-3 grid gap-1">
              <p className="flex items-center gap-2 text-xl font-semibold">
                <StateDot state={person.state} />
                {STATES[person.state].label}
              </p>
              <InFront person={person} />
              <p className="text-muted">
                {person.last_seen_at
                  ? `${person.device_name}, seen ${formatElapsed(person.last_seen_at, at)} ago`
                  : "No computer is linked."}
              </p>
            </div>
          )
        }
      </LoadState>
    </Panel>
  );
}

function Day({ id }: { id: string }) {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const [day, setDay] = useState(today);
  const attendance = useOrgQuery<AttendanceDay[]>(`/attendance/${id}`, {
    first_day: day,
    last_day: day,
  });
  const timeline = useQuery({
    queryKey: [orgId, "timeline", id, day],
    queryFn: () => api<Timeline>("/activity/timeline", { orgId, query: { employee_id: id, day } }),
    enabled: can("activity.read"),
  });
  return (
    <Part title="One day" action={<DayField label="Day" value={day} onChange={setDay} />}>
      <LoadState query={attendance}>
        {([entry]) => <DayView entry={entry} timeline={timeline.data} />}
      </LoadState>
      {can("screenshots.read") && <Pictures key={day} id={id} day={day} />}
    </Part>
  );
}

/** Shown only when there are pictures of this day. */
function Pictures({ id, day }: { id: string; day: string }) {
  const { can } = useSession();
  const [page, setPage] = useState(1);
  const shots = useOrgQuery<ScreenshotPage>("/screenshots", {
    first_day: day,
    last_day: day,
    employee_id: id,
    page,
    page_size: 12,
  });
  if (shots.data?.total === 0) return null;
  return (
    <section aria-label="Pictures of the screens" className="mt-6">
      <h3 className="mb-3 font-semibold">Pictures of the screens</h3>
      <LoadState query={shots}>
        {(data) => (
          <Gallery
            key={page}
            path="/screenshots"
            data={data}
            byHour
            canDelete={can("screenshots.delete")}
            onPage={setPage}
          />
        )}
      </LoadState>
    </section>
  );
}

function TwoWeeks({ id }: { id: string }) {
  const last = today();
  const days = useOrgQuery<AttendanceDay[]>(`/attendance/${id}`, {
    first_day: addDays(last, -13),
    last_day: last,
  });
  const time = (entry: AttendanceDay, seconds: number) =>
    entry.status === "present" ? formatDuration(seconds) : "";
  return (
    <Part title="Last 14 days">
      <LoadState query={days}>
        {(rows) => (
          <Panel className="overflow-x-auto">
            <table aria-label="Last 14 days" className="w-full text-left">
              <thead className={tableHead}>
                <tr>
                  {["Day", "Status", "Present", "Active", "Idle", "Breaks"].map((name) => (
                    <th key={name} scope="col" className="px-4 py-3 font-medium">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line whitespace-nowrap tabular-nums [&_td]:px-4 [&_td]:py-2.5">
                {rows.map((entry) => (
                  <tr key={entry.day}>
                    <td>
                      <Link
                        className="link"
                        href={`/app/attendance/day?employee=${id}&day=${entry.day}`}
                      >
                        {formatDay(entry.day)}
                      </Link>
                    </td>
                    <td>
                      <StatusBadges entry={entry} />
                    </td>
                    <td>{presence(entry)}</td>
                    <td>{time(entry, entry.active_seconds)}</td>
                    <td>{time(entry, entry.idle_seconds)}</td>
                    <td>{time(entry, entry.break_seconds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        )}
      </LoadState>
    </Part>
  );
}

function Usage({ id }: { id: string }) {
  const last = today();
  const query = { first_day: addDays(last, -13), last_day: last, employee_id: id };
  const programs = useOrgQuery<UsageTotal[]>("/activity/applications", query);
  const websites = useOrgQuery<UsageTotal[]>("/activity/websites", query);
  return (
    <Part title="Programs and websites in the last 14 days">
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <LoadState query={programs}>
          {(rows) => <UsageList title="Programs" rows={rows.slice(0, 10)} />}
        </LoadState>
        <LoadState query={websites}>
          {(rows) => <UsageList title="Websites" rows={rows.slice(0, 10)} />}
        </LoadState>
      </div>
    </Part>
  );
}

function Computers({ id }: { id: string }) {
  const [page, setPage] = useState(1);
  const devices = useOrgQuery<Page<Device>>("/devices", { employee_id: id, page });
  return (
    <Part title="Computers">
      <DataTable
        label="Computers"
        query={devices}
        rowKey={(d) => d.id}
        onPage={setPage}
        empty="No computer is linked."
        columns={[
          { header: "Computer", cell: (d) => d.name, className: "font-medium" },
          {
            header: "Status",
            cell: (d) => (
              <span className="flex flex-wrap gap-1.5">
                <Badge tone={d.status === "online" ? "good" : "plain"}>
                  {d.status === "online" ? "Connected" : "Not connected"}
                </Badge>
                {d.issues.map((issue) => (
                  <Badge key={issue} tone="warn">
                    {ISSUES[issue].title}
                  </Badge>
                ))}
              </span>
            ),
          },
          { header: "Last contact", cell: (d) => formatDateTime(d.last_seen_at) },
          { header: "Linked", cell: (d) => formatDateTime(d.enrolled_at) },
          { header: "Agent", cell: (d) => d.agent_version },
        ]}
      />
    </Part>
  );
}

function History({ id }: { id: string }) {
  const orgId = useSession().org.organization_id;
  const [page, setPage] = useState(1);
  const entries = useQuery({
    queryKey: [orgId, "audit", "employee", id, page],
    queryFn: () =>
      api<Page<AuditLog>>("/audit-logs", { orgId, query: { target_id: id, page, page_size: 10 } }),
  });
  return (
    <Part title="Changes to this record">
      <DataTable
        label="Changes"
        query={entries}
        rowKey={(e) => e.id}
        onPage={setPage}
        empty="Nothing was changed yet."
        columns={[
          {
            header: "When",
            cell: (e) => formatDateTime(e.created_at),
            className: "whitespace-nowrap",
          },
          { header: "Who", cell: (e) => actorOf(e) },
          {
            header: "What",
            cell: (e) => (
              <>
                {describeAction(e.action)}
                {describeDetails(e.details).map((line) => (
                  <span key={line} className="block text-sm text-muted">
                    {line}
                  </span>
                ))}
              </>
            ),
          },
        ]}
      />
    </Part>
  );
}
