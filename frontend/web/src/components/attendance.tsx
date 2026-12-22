"use client";

import { LoadState } from "@/components/load-state";
import { Badge } from "@/components/ui/feedback";
import { Panel } from "@/components/ui/panel";
import type { AttendanceDay, Schemas } from "@/lib/api";
import { formatDuration, formatTime } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";

export const STATUS: Record<AttendanceDay["status"], string> = {
  present: "Present",
  expected: "Not in yet",
  absent: "Absent",
  leave: "On leave",
  holiday: "Holiday",
  day_off: "Day off",
};

export function StatusBadges({ entry }: { entry: AttendanceDay }) {
  return (
    <span className="flex flex-wrap gap-1.5">
      <Badge tone={entry.status === "present" ? "brand" : "plain"}>
        {entry.status === "holiday" && entry.holiday ? entry.holiday : STATUS[entry.status]}
      </Badge>
      {entry.late_seconds > 0 && <Badge>Late by {formatDuration(entry.late_seconds)}</Badge>}
      {entry.adjustment_reason && <Badge>Corrected</Badge>}
    </span>
  );
}

/** "09:30 to 18:00" in the employee's time zone. */
export function presence(entry: AttendanceDay) {
  if (!entry.first_in || !entry.last_out) return "";
  return `${formatTime(entry.first_in, entry.timezone)} to ${formatTime(entry.last_out, entry.timezone)}`;
}

type Numbers = { label: string; value: string | number }[];

export function Figures({ items }: { items: Numbers }) {
  return (
    <Panel>
      <dl className="flex flex-wrap">
        {items.map(({ label, value }) => (
          <div key={label} className="min-w-32 flex-1 px-5 py-4">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

export function AttendanceSummary({
  day,
  teamId = "",
  withTimes,
}: {
  day: string;
  teamId?: string;
  withTimes?: boolean;
}) {
  const summary = useOrgQuery<Schemas["AttendanceSummary"]>("/attendance/summary", {
    day,
    team_id: teamId,
  });
  return (
    <LoadState query={summary}>
      {(data) => (
        <div className="grid gap-3">
          <Figures
            items={[
              { label: "Present", value: data.present },
              { label: "Late", value: data.late },
              { label: "Not in yet", value: data.expected },
              { label: "Absent", value: data.absent },
              { label: "On leave", value: data.leave },
            ]}
          />
          {withTimes && data.present > 0 && (
            <Figures
              items={[
                {
                  label: "Average active time",
                  value: formatDuration(data.active_seconds / data.present),
                },
                {
                  label: "Average idle time",
                  value: formatDuration(data.idle_seconds / data.present),
                },
                { label: "Attendance in total", value: formatDuration(data.attendance_seconds) },
              ]}
            />
          )}
        </div>
      )}
    </LoadState>
  );
}
