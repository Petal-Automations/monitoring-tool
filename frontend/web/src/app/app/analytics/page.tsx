"use client";

import { Download } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { DepartmentField, TeamField } from "@/components/day-field";
import { LoadState } from "@/components/load-state";
import { PeriodFields } from "@/components/period-fields";
import { RequirePermission } from "@/components/require-permission";
import { StackedBars } from "@/components/stacked-bars";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/field";
import { Empty, PageHeader, Panel, tableHead } from "@/components/ui/panel";
import type { AttendanceAnalytics, GroupMetrics, Metrics } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { countDays, daysOf, intervalFor, type Days, type Interval } from "@/lib/period";
import { useSession } from "@/lib/session";
import { formatDuration, today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";
import { averageDay, hourTicks, PRESENCE, presenceDays, TIME } from "./bars";

export default function AnalyticsPage() {
  return (
    <RequirePermission permission="attendance.read">
      <Analytics />
    </RequirePermission>
  );
}

function Analytics() {
  const { can } = useSession();
  const [days, setDays] = useState(() => daysOf("28", today()));
  const [chosen, setChosen] = useState<Interval | "">("");
  const [team_id, setTeam] = useState("");
  const [department_id, setDepartment] = useState("");
  const interval = chosen || intervalFor(days);
  const scope = { ...days, team_id, department_id };
  const found = useOrgQuery<AttendanceAnalytics>("/analytics/attendance", { ...scope, interval });
  return (
    <>
      <PageHeader
        title="Analytics"
        description="Attendance and working time over a period, next to the same number of days before it. Idle only means no keyboard or mouse input, so these numbers do not measure how well someone works."
        action={
          can("reports.create") && (
            <Button asChild variant="secondary">
              <Link href="/app/reports">
                <Download aria-hidden />
                Download a report
              </Link>
            </Button>
          )
        }
      />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <PeriodFields initial="28" days={days} onChange={setDays} />
        <SelectField
          label="Show each"
          value={interval}
          onChange={(event) => setChosen(event.target.value as Interval)}
        >
          <option value="day">Day</option>
          <option value="week">Week</option>
          <option value="month">Month</option>
        </SelectField>
        <TeamField value={team_id} onChange={setTeam} />
        <DepartmentField value={department_id} onChange={setDepartment} />
      </div>
      <div className="grid grid-cols-1 gap-6">
        <LoadState query={found}>
          {(data) =>
            data.people === 0 ? (
              <Panel>
                <Empty>There are no active employees in this selection.</Empty>
              </Panel>
            ) : (
              <Numbers data={data} interval={interval} />
            )
          }
        </LoadState>
        <Comparison scope={scope} />
      </div>
    </>
  );
}

const share = (part: number, whole: number) => (whole ? part / whole : null);
const percent = (value: number) => `${Math.round(value * 100)}%`;

type Figure = { label: string; of: (m: Metrics) => number | null; format: (v: number) => string };

const FIGURES: Figure[] = [
  {
    label: "Attendance rate",
    of: (m) => share(m.present_days, m.present_days + m.absent_days),
    format: percent,
  },
  {
    label: "Worked per person and day",
    of: (m) => share(m.worked_seconds, m.present_days),
    format: formatDuration,
  },
  {
    label: "Active share of worked time",
    of: (m) => share(m.active_seconds, m.active_seconds + m.idle_seconds),
    format: percent,
  },
  { label: "Late arrivals", of: (m) => m.late_days, format: String },
  { label: "Overtime in total", of: (m) => m.overtime_seconds, format: formatDuration },
];

function Numbers({ data, interval }: { data: AttendanceAnalytics; interval: Interval }) {
  const days = averageDay(data.periods, interval);
  const length = countDays(data);
  return (
    <>
      <Panel aria-label="Summary" className="overflow-hidden">
        <dl className="-mr-px flex flex-wrap">
          {FIGURES.map(({ label, of, format }) => {
            const [now, before] = [of(data.total), of(data.previous)];
            return (
              <div key={label} className="min-w-44 flex-1 border-r border-line px-5 py-4">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">
                  {now === null ? "No data" : format(now)}
                  <span className="block text-sm font-normal tracking-normal text-muted">
                    {before === null ? "no data before" : `${format(before)} before`}
                  </span>
                </dd>
              </div>
            );
          })}
        </dl>
        <p className="border-t border-line px-5 py-3 text-sm text-muted">
          {data.people} {data.people === 1 ? "person" : "people"}, {formatDay(data.first_day)} to{" "}
          {formatDay(data.last_day)}. “Before” means the {length === 1 ? "day" : `${length} days`}{" "}
          right before.
        </p>
      </Panel>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <StackedBars
          title="Average working day"
          description="For each person on a day when they were present"
          series={TIME}
          bars={days}
          ticks={hourTicks(days)}
          format={formatDuration}
        />
        <StackedBars
          title="Attendance"
          description="Working days of all people, one for each person and day"
          series={PRESENCE}
          bars={presenceDays(data.periods, interval)}
          format={(value) => value.toLocaleString("en-IN")}
        />
      </div>
    </>
  );
}

type By = "team" | "department" | "employee";
const ROWS = 50;

/** Teams, departments or people side by side. */
function Comparison({ scope }: { scope: Days & { team_id: string; department_id: string } }) {
  const [by, setBy] = useState<By>("team");
  const [all, setAll] = useState(false);
  const groups = useOrgQuery<GroupMetrics[]>("/analytics/groups", { ...scope, by });
  return (
    <section aria-label="Comparison">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">Side by side</h2>
        <div className="w-48">
          <SelectField
            label="Compare"
            value={by}
            onChange={(event) => setBy(event.target.value as By)}
          >
            <option value="team">Teams</option>
            <option value="department">Departments</option>
            <option value="employee">Employees</option>
          </SelectField>
        </div>
      </div>
      <LoadState query={groups}>
        {(rows) => (
          <Panel className="overflow-hidden">
            <div className="overflow-x-auto">
              <table aria-label="Comparison" className="w-full text-left">
                <thead className={tableHead}>
                  <tr>
                    {[
                      "Name",
                      "Attendance rate",
                      "Late",
                      "Worked per day",
                      "Active share",
                      "Overtime",
                    ].map((title, i) => (
                      <th
                        key={title}
                        scope="col"
                        className={cn("whitespace-nowrap px-4 py-3 font-medium", i && "text-right")}
                      >
                        {title}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {(all ? rows : rows.slice(0, ROWS)).map((row) => (
                    <tr key={row.id ?? "none"} className="transition-colors hover:bg-sunken">
                      <th scope="row" className="min-w-40 px-4 py-3 font-medium">
                        <GroupName row={row} by={by} days={scope} />
                      </th>
                      {[FIGURES[0], FIGURES[3], FIGURES[1], FIGURES[2], FIGURES[4]].map(
                        (figure) => {
                          const value = figure.of(row.metrics);
                          return (
                            <td
                              key={figure.label}
                              className="whitespace-nowrap px-4 py-3 text-right tabular-nums"
                            >
                              {value === null ? (
                                <span className="text-muted">No data</span>
                              ) : (
                                figure.format(value)
                              )}
                            </td>
                          );
                        },
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {rows.length === 0 && <Empty>Nobody is in this selection.</Empty>}
            {!all && rows.length > ROWS && (
              <button
                type="button"
                className="w-full border-t border-line px-4 py-3 text-sm font-medium text-brand"
                onClick={() => setAll(true)}
              >
                Show all {rows.length}
              </button>
            )}
          </Panel>
        )}
      </LoadState>
    </section>
  );
}

function GroupName({ row, by, days }: { row: GroupMetrics; by: By; days: Days }) {
  const { can } = useSession();
  if (by !== "employee") {
    return (
      <>
        {row.name ?? (by === "team" ? "No team" : "No department")}
        <span className="block text-sm font-normal text-muted">
          {row.people} {row.people === 1 ? "person" : "people"}
        </span>
      </>
    );
  }
  const href = can("employees.read")
    ? `/app/employees/details?employee=${row.id}`
    : `/app/attendance/day?employee=${row.id}&day=${days.last_day}`;
  return (
    <Link href={href} className="link">
      {row.name}
    </Link>
  );
}
