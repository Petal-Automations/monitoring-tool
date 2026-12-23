"use client";

import type { ReactNode } from "react";

import { LoadState } from "@/components/load-state";
import { Badge, type Tone } from "@/components/ui/feedback";
import { Panel } from "@/components/ui/panel";
import type { AttendanceDay, Schemas } from "@/lib/api";
import { formatDuration, formatTime } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";

export const STATUS: Record<AttendanceDay["status"], string> = {
  present: "Present",
  expected: "Not in yet",
  absent: "Absent",
  leave: "On leave",
  holiday: "Holiday",
  day_off: "Day off",
};

const TONE: Record<AttendanceDay["status"], Tone> = {
  present: "good",
  expected: "plain",
  absent: "danger",
  leave: "brand",
  holiday: "plain",
  day_off: "plain",
};

export function StatusBadges({ entry }: { entry: AttendanceDay }) {
  return (
    <span className="flex flex-wrap gap-1.5">
      <Badge tone={TONE[entry.status]}>
        {entry.status === "holiday" && entry.holiday ? entry.holiday : STATUS[entry.status]}
      </Badge>
      {entry.late_seconds > 0 && (
        <Badge tone="warn">Late by {formatDuration(entry.late_seconds)}</Badge>
      )}
      {entry.adjustment_reason && <Badge>Corrected</Badge>}
    </span>
  );
}

/** "09:30 to 18:00" in the employee's time zone. */
export function presence(entry: AttendanceDay) {
  if (!entry.first_in || !entry.last_out) return "";
  return `${formatTime(entry.first_in, entry.timezone)} to ${formatTime(entry.last_out, entry.timezone)}`;
}

type Figure = { label: string; value: ReactNode; note?: ReactNode };

/** Numbers side by side. Each row fills the width, however many fit. */
export function Figures({ items, className }: { items: Figure[]; className?: string }) {
  return (
    <Panel className={cn("overflow-hidden", className)}>
      <dl className="-mb-px -mr-px flex flex-wrap">
        {items.map(({ label, value, note }) => (
          <div key={label} className="min-w-36 flex-1 border-b border-r border-line px-5 py-4">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{value}</dd>
            {note && <dd className="mt-0.5 text-sm text-muted">{note}</dd>}
          </div>
        ))}
      </dl>
    </Panel>
  );
}

export function AttendanceSummary({ day, teamId = "" }: { day: string; teamId?: string }) {
  const summary = useOrgQuery<Schemas["AttendanceSummary"]>("/attendance/summary", {
    day,
    team_id: teamId,
  });
  return (
    <LoadState query={summary}>
      {(data) => (
        <Figures
          items={[
            { label: "Present", value: data.present },
            { label: "Late", value: data.late },
            { label: "Not in yet", value: data.expected },
            { label: "Absent", value: data.absent },
            { label: "On leave", value: data.leave },
          ]}
        />
      )}
    </LoadState>
  );
}
