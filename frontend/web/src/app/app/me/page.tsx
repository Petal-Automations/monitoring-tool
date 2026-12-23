"use client";

import { useQuery } from "@tanstack/react-query";
import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Avatar } from "@/components/avatar";
import { StatusBadges } from "@/components/attendance";
import { DayField } from "@/components/day-field";
import { DayView } from "@/components/day-view";
import { Gallery } from "@/components/gallery";
import { InFront, StateDot, STATES } from "@/components/live";
import { LoadState } from "@/components/load-state";
import { CheckedList, PageHeader, Panel, tableHead } from "@/components/ui/panel";
import { TextField } from "@/components/ui/field";
import {
  api,
  type AttendanceDay,
  type LivePerson,
  type Schemas,
  type ScreenshotPage,
  type Timeline,
} from "@/lib/api";
import { useSession } from "@/lib/session";
import { addDays, formatDuration } from "@/lib/time";
import { describeHours, formatDateTime, formatDay, WEEKDAYS } from "@/lib/format";
import { useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";

type Dashboard = Schemas["EmployeeDashboard"];

export default function MyWorkPage() {
  const mine = useOrgQuery<Dashboard>("/employee/dashboard");
  const monitoring = useOrgQuery<Schemas["MonitoringStatus"]>("/employee/monitoring-status");
  return (
    <LoadState query={mine}>
      {(data) => (
        <>
          <PageHeader
            picture={<Avatar name={data.full_name} size="lg" />}
            title={data.full_name}
            description={[data.job_title, data.team_name].filter(Boolean).join(", ")}
          />
          <div className="grid grid-cols-1 gap-6">
            <LoadState query={monitoring}>
              {(status) => (
                <Panel className="p-5 sm:p-6">
                  <h2 className="flex items-center gap-3 text-xl font-semibold tracking-tight">
                    <span
                      aria-hidden
                      className={cn(
                        "grid size-10 place-items-center rounded-full",
                        status.monitoring_active ? "bg-good-soft text-good" : "bg-ink/6 text-muted",
                      )}
                    >
                      {status.monitoring_active ? (
                        <Eye className="size-5" />
                      ) : (
                        <EyeOff className="size-5" />
                      )}
                    </span>
                    Monitoring is {status.monitoring_active ? "on" : "off"}
                  </h2>
                  <p className="mt-3 max-w-prose text-muted">{status.explanation}</p>
                  {status.data_collected.length > 0 && (
                    <CheckedList lines={status.data_collected} className="mt-4" />
                  )}
                  {status.ai_provider && (
                    <p className="mt-2 max-w-prose">
                      Managers can have AI summaries written by {status.ai_provider}. It receives
                      numbers about attendance and computer use, with a code instead of your name,
                      and no screenshots.
                    </p>
                  )}
                  <OwnDevices />
                  {status.privacy_contact_email && (
                    <p className="mt-2">
                      Questions about monitoring?{" "}
                      <a className="underline" href={`mailto:${status.privacy_contact_email}`}>
                        {status.privacy_contact_email}
                      </a>
                    </p>
                  )}
                </Panel>
              )}
            </LoadState>
            <OwnLive />
            <OwnDay today={data.today} />
            <OwnDays today={data.today} />
            <OwnExport today={data.today} />
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <Panel className="p-5">
                <h2 className="text-lg font-semibold tracking-tight">
                  Today, {formatDay(data.today)}
                </h2>
                <p className="mt-1 text-xl font-semibold tabular-nums">{todayText(data)}</p>
                <h3 className="mt-6 text-sm font-medium text-muted">{data.schedule_name}</h3>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 tabular-nums">
                  {data.schedule_days.map((d) => (
                    <div key={d.weekday} className="contents">
                      <dt className="text-muted">{WEEKDAYS[d.weekday]}</dt>
                      <dd>{describeHours(d)}</dd>
                    </div>
                  ))}
                </dl>
                <p className="mt-3 text-sm text-muted">Times are in {data.timezone}.</p>
              </Panel>
              <Panel className="p-5">
                <h2 className="text-lg font-semibold tracking-tight">Your record</h2>
                <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
                  {[
                    ["Work email", data.work_email],
                    ["Employee code", data.employee_code],
                    ["Department", data.department_name],
                    ["Team leads", data.team_leads.join(", ")],
                    ["Location", data.location_name],
                  ].map(([label, value]) => (
                    <div key={label} className="contents">
                      <dt className="text-muted">{label}</dt>
                      <dd className="[overflow-wrap:anywhere]">{value || "Not set"}</dd>
                    </div>
                  ))}
                </dl>
                <h3 className="mt-6 font-semibold">Upcoming holidays</h3>
                {data.upcoming_holidays.length === 0 ? (
                  <p className="mt-1 text-muted">None are planned.</p>
                ) : (
                  <ul className="mt-2 grid gap-1">
                    {data.upcoming_holidays.map((h) => (
                      <li key={`${h.day}${h.name}`} className="flex justify-between gap-4">
                        <span>{h.name}</span>
                        <span className="tabular-nums text-muted">{formatDay(h.day)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </div>
          </div>
        </>
      )}
    </LoadState>
  );
}

/** The live page of the managers has this line about the person. */
function OwnLive() {
  const orgId = useSession().org.organization_id;
  const live = useQuery({
    queryKey: [orgId, "own-live"],
    queryFn: () => api<LivePerson>("/employee/live", { orgId }),
    refetchInterval: 30_000,
  });
  return (
    <Panel className="p-5" aria-label="Right now">
      <h2 className="text-lg font-semibold tracking-tight">Right now</h2>
      <p className="mt-1 text-muted">Your managers see this on their live page.</p>
      <LoadState query={live}>
        {(person) => (
          <div className="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <strong className="flex items-center gap-2 text-xl font-semibold tracking-tight">
              <StateDot state={person.state} />
              {STATES[person.state].label}
            </strong>
            <InFront person={person} />
          </div>
        )}
      </LoadState>
    </Panel>
  );
}

const exportSchema = z
  .object({ first_day: z.string().min(1, "Choose a date"), last_day: z.string() })
  .refine((v) => v.last_day >= v.first_day, {
    path: ["last_day"],
    message: "The last day must not be before the first",
  })
  .refine((v) => v.last_day <= addDays(v.first_day, 30), {
    path: ["last_day"],
    message: "Choose at most 31 days",
  });

/** Everything that was recorded about the person, as a file. */
function OwnExport({ today }: { today: string }) {
  const orgId = useSession().org.organization_id;
  return (
    <Panel className="p-5" aria-label="Your data">
      <h2 className="text-lg font-semibold tracking-tight">Your data</h2>
      <p className="mb-4 mt-1 max-w-prose text-muted">
        Download what was recorded about you, and who opened pictures of your screens. The file is
        in JSON, a format that other programs can read. Save the pictures themselves from the day
        above.
      </p>
      <ApiForm
        schema={exportSchema}
        defaults={{ first_day: addDays(today, -6), last_day: today }}
        submitLabel="Download"
        onSubmit={async (values) => {
          const data = await api<unknown>("/employee/export", { orgId, query: values });
          save(data, `workpulse-${values.first_day}-to-${values.last_day}.json`);
        }}
      >
        {(form, error) => (
          <div className="grid gap-4 sm:max-w-md sm:grid-cols-2">
            <TextField
              label="First day"
              type="date"
              error={error("first_day")}
              {...form.register("first_day")}
            />
            <TextField
              label="Last day"
              type="date"
              error={error("last_day")}
              {...form.register("last_day")}
            />
          </div>
        )}
      </ApiForm>
    </Panel>
  );
}

function save(data: unknown, name: string) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

/** What was recorded about one day. It is the same view that a manager has. */
function OwnDay({ today }: { today: string }) {
  const [day, setDay] = useState(today);
  const attendance = useOrgQuery<AttendanceDay[]>("/employee/attendance", {
    first_day: day,
    last_day: day,
  });
  const timeline = useOrgQuery<Timeline>("/employee/activity", { day });
  return (
    <section aria-label="Your day">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Your day</h2>
          <p className="text-muted">Your managers see the same.</p>
        </div>
        <DayField label="Day" value={day} onChange={setDay} />
      </div>
      <LoadState query={attendance}>
        {([entry]) => (
          <LoadState query={timeline}>
            {(recorded) => <DayView entry={entry} timeline={recorded} />}
          </LoadState>
        )}
      </LoadState>
      <OwnScreenshots key={day} day={day} />
    </section>
  );
}

/** Two weeks with the same numbers that managers see in their analytics. */
function OwnDays({ today }: { today: string }) {
  const days = useOrgQuery<AttendanceDay[]>("/employee/attendance", {
    first_day: addDays(today, -13),
    last_day: today,
  });
  return (
    <Panel aria-label="Your last 14 days">
      <h2 className="px-5 pt-5 font-semibold">Your last 14 days</h2>
      <p className="px-5 pt-1 text-muted">
        Worked time is active and idle time together. Overtime is worked time beyond the planned
        hours of that day.
      </p>
      <LoadState query={days}>
        {(rows) => (
          <div className="mt-3 overflow-x-auto">
            <table aria-label="Your last 14 days" className="w-full text-left">
              <thead className={tableHead}>
                <tr>
                  {["Day", "Status", "Active", "Idle", "Worked", "Planned", "Overtime"].map(
                    (title, i) => (
                      <th
                        key={title}
                        scope="col"
                        className={cn(
                          "whitespace-nowrap px-5 py-2.5 font-medium",
                          i > 1 && "text-right",
                        )}
                      >
                        {title}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-line tabular-nums">
                {rows.map((d) => (
                  <tr key={d.day}>
                    <th scope="row" className="whitespace-nowrap px-5 py-2.5 font-normal">
                      {formatDay(d.day)}
                    </th>
                    <td className="px-5 py-2.5">
                      <StatusBadges entry={d} />
                    </td>
                    {[
                      d.active_seconds,
                      d.idle_seconds,
                      d.worked_seconds,
                      d.planned_seconds,
                      d.overtime_seconds,
                    ].map((seconds, i) => (
                      <td key={i} className="whitespace-nowrap px-5 py-2.5 text-right">
                        {seconds > 0 && formatDuration(seconds)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </LoadState>
    </Panel>
  );
}

/** Shown only when there are pictures of this day. */
function OwnScreenshots({ day }: { day: string }) {
  const [page, setPage] = useState(1);
  const path = "/employee/screenshots";
  const shots = useOrgQuery<ScreenshotPage>(path, {
    first_day: day,
    last_day: day,
    page,
    page_size: 12,
  });
  if (shots.data?.total === 0) return null;
  return (
    <section aria-label="Pictures of your screens" className="mt-6">
      <h3 className="mb-3 font-semibold">Pictures of your screens</h3>
      <LoadState query={shots}>
        {(data) => <Gallery key={page} path={path} data={data} onPage={setPage} />}
      </LoadState>
    </section>
  );
}

/** The computers behind the monitoring status. Shows nothing when there are none. */
function OwnDevices() {
  const devices = useOrgQuery<Schemas["OwnDevice"][]>("/employee/devices");
  return (
    <LoadState query={devices}>
      {(rows) =>
        rows.length > 0 && (
          <ul className="mt-3 grid gap-1">
            {rows.map((d) => (
              <li key={d.name + d.enrolled_at}>
                <strong>{d.name}</strong>:{" "}
                {d.status === "online"
                  ? "connected now"
                  : `last connected ${formatDateTime(d.last_seen_at)}`}
              </li>
            ))}
          </ul>
        )
      }
    </LoadState>
  );
}

function todayText(data: Dashboard) {
  if (data.today_holiday) return `Holiday: ${data.today_holiday}`;
  return data.today_hours ? describeHours(data.today_hours) : "Day off";
}
