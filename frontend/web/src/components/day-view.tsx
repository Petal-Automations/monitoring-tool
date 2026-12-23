"use client";

import { useState } from "react";

import { Panel } from "@/components/ui/panel";
import type { AttendanceDay, Timeline, UsageTotal } from "@/lib/api";
import { formatDuration, formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import { Figures, presence, StatusBadges } from "./attendance";

type Entry = Timeline["activity"][number];

const KINDS: Record<string, { label: string; className: string }> = {
  active: { label: "Active", className: "bg-mark-active h-12" },
  idle: { label: "Idle", className: "bg-mark-idle h-6" },
  break: { label: "Break", className: "bg-mark-break h-6" },
};
const HOUR = 3_600_000;

/** One person's working day. A manager and the employee see the same. */
export function DayView({ entry, timeline }: { entry: AttendanceDay; timeline?: Timeline }) {
  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <StatusBadges entry={entry} />
        {entry.first_in && (
          <span className="tabular-nums">
            {presence(entry)} <span className="text-muted">({entry.timezone})</span>
          </span>
        )}
        {entry.adjustment_reason && (
          <span className="text-muted">Corrected: {entry.adjustment_reason}</span>
        )}
      </div>
      {entry.status === "present" && (
        <Figures
          items={[
            { label: "Attendance", value: formatDuration(entry.attendance_seconds) },
            { label: "Active", value: formatDuration(entry.active_seconds) },
            { label: "Idle", value: formatDuration(entry.idle_seconds) },
            { label: "Breaks", value: formatDuration(entry.break_seconds) },
          ]}
        />
      )}
      {timeline && timeline.activity.length > 0 && <Strip timeline={timeline} />}
      {timeline && timeline.usage.length > 0 && (
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <UsageList title="Programs" rows={totals(timeline.usage, "application")} />
          <UsageList title="Websites" rows={totals(timeline.usage, "website")} />
        </div>
      )}
    </div>
  );
}

const length = (e: Entry) => (Date.parse(e.ended_at) - Date.parse(e.started_at)) / 1000;

function totals(usage: Entry[], kind: string): UsageTotal[] {
  const seconds = new Map<string, number>();
  for (const e of usage) {
    if (e.kind === kind && e.name) seconds.set(e.name, (seconds.get(e.name) ?? 0) + length(e));
  }
  return [...seconds]
    .map(([name, value]) => ({ name, seconds: value, employees: 1 }))
    .sort((a, b) => b.seconds - a.seconds)
    .slice(0, 10);
}

/** The day from left to right. What the strip leaves empty is time without any report. */
function Strip({ timeline }: { timeline: Timeline }) {
  const [shown, setShown] = useState<Entry | null>(null);
  const { activity, timezone } = timeline;
  // Whole hours on the local clock, which are half hours in UTC for India.
  const first = Date.parse(activity[0].started_at);
  const from =
    first -
    (first % 60_000) -
    Number(formatTime(activity[0].started_at, timezone).slice(3)) * 60_000;
  const last = Math.max(...activity.map((e) => Date.parse(e.ended_at)));
  const to = from + Math.ceil((last - from) / HOUR) * HOUR;
  const left = (moment: number) => `${((moment - from) / (to - from)) * 100}%`;
  const hours = (to - from) / HOUR;
  const step = Math.ceil(hours / 8);
  const describe = (e: Entry) =>
    `${KINDS[e.kind].label} ${formatTime(e.started_at, timezone)} to ${formatTime(e.ended_at, timezone)}, ${formatDuration(length(e))}`;

  return (
    <Panel className="p-5" aria-label="Timeline">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <h2 className="text-lg font-semibold tracking-tight">Timeline</h2>
        <ul className="flex flex-wrap gap-4 text-sm text-muted">
          {Object.values(KINDS).map(({ label, className }) => (
            <li key={label} className="flex items-center gap-1.5">
              <span className={cn(className, "size-3 rounded-sm")} aria-hidden />
              {label}
            </li>
          ))}
        </ul>
      </div>
      <div aria-hidden className="mt-4" onPointerLeave={() => setShown(null)}>
        <div className="relative h-12 border-b border-line">
          {activity.map((e) => {
            const start = Date.parse(e.started_at);
            const width = ((Date.parse(e.ended_at) - start) / (to - from)) * 100;
            return (
              <span
                key={e.kind + e.started_at}
                className="absolute bottom-0 flex h-12 items-end px-px"
                style={{ left: left(start), width: `max(3px, ${width}%)` }}
                onPointerEnter={() => setShown(e)}
              >
                <span className={cn("w-full rounded-t-sm", KINDS[e.kind].className)} />
              </span>
            );
          })}
        </div>
        <div className="relative mt-1 h-5 text-xs tabular-nums text-muted">
          {Array.from(
            { length: Math.floor(hours / step) + 1 },
            (_, i) => from + i * step * HOUR,
          ).map((moment) => (
            <span
              key={moment}
              className={cn(
                "absolute",
                moment === from ? "" : moment === to ? "-translate-x-full" : "-translate-x-1/2",
              )}
              style={{ left: left(moment) }}
            >
              {formatTime(new Date(moment).toISOString(), timezone)}
            </span>
          ))}
        </div>
        <p className="mt-2 text-sm tabular-nums text-muted">
          {shown ? describe(shown) : "Point at a part of the day to see its times."}
        </p>
      </div>
      <details className="mt-3">
        <summary className="cursor-pointer text-sm text-brand">Show as a list</summary>
        <ul className="mt-2 grid max-h-64 gap-1 overflow-y-auto text-sm tabular-nums" tabIndex={0}>
          {activity.map((e) => (
            <li key={e.kind + e.started_at}>{describe(e)}</li>
          ))}
        </ul>
      </details>
    </Panel>
  );
}

/** A share as a bar on a track. The number itself is always written next to it. */
export function Meter({ part, muted }: { part: number; muted?: boolean }) {
  return (
    <div aria-hidden className="mt-1.5 h-2 overflow-hidden rounded-full bg-ink/6">
      <div
        className={cn("h-full rounded-full", muted ? "bg-mark-idle" : "bg-mark-active")}
        style={{ width: `max(4px, ${part * 100}%)` }}
      />
    </div>
  );
}

export function UsageList(props: { title: string; rows: UsageTotal[]; people?: boolean }) {
  const most = props.rows[0]?.seconds ?? 0;
  return (
    <Panel className="p-5" aria-label={props.title}>
      <h2 className="text-lg font-semibold tracking-tight">{props.title}</h2>
      {props.rows.length === 0 ? (
        <p className="mt-2 text-muted">Nothing was recorded.</p>
      ) : (
        <ul className="mt-3 grid gap-3">
          {props.rows.map((row) => (
            <li key={row.name}>
              <div className="flex justify-between gap-4">
                <span className="min-w-0 [overflow-wrap:anywhere]">{row.name}</span>
                <span className="shrink-0 tabular-nums text-muted">
                  {formatDuration(row.seconds)}
                  {props.people &&
                    `, ${row.employees} ${row.employees === 1 ? "person" : "people"}`}
                </span>
              </div>
              <Meter part={row.seconds / most} />
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
