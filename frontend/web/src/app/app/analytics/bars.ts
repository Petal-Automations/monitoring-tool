import type { Bars, Series } from "@/components/stacked-bars";
import type { AttendanceAnalytics } from "@/lib/api";
import { formatDay } from "@/lib/format";
import type { Interval } from "@/lib/period";

type Period = AttendanceAnalytics["periods"][number];
const HOUR = 3600;

export const TIME: Series[] = [
  { key: "active", label: "Active", color: "var(--color-mark-active)" },
  { key: "idle", label: "Idle", color: "var(--color-mark-idle)" },
  { key: "break", label: "Break", color: "var(--color-mark-break)" },
];
export const PRESENCE: Series[] = [
  { key: "present", label: "Present", color: "var(--color-mark-active)" },
  { key: "leave", label: "On leave", color: "var(--color-mark-break)" },
  { key: "absent", label: "Absent", color: "var(--color-mark-absent)" },
];

function shortLabel(day: string, interval: Interval) {
  return new Intl.DateTimeFormat("en-IN", {
    ...(interval !== "month" && { day: "numeric" }),
    month: "short",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));
}

const named = (p: Period, interval: Interval) => ({
  label: shortLabel(p.first_day, interval),
  title:
    p.first_day === p.last_day
      ? formatDay(p.first_day)
      : `${formatDay(p.first_day)} to ${formatDay(p.last_day)}`,
});

/** Active, idle and break time for each person on a day when they were present. */
export function averageDay(periods: Period[], interval: Interval): Bars {
  return periods.map((p) => {
    const each = p.metrics.present_days || 1;
    return {
      ...named(p, interval),
      values: {
        active: p.metrics.active_seconds / each,
        idle: p.metrics.idle_seconds / each,
        break: p.metrics.break_seconds / each,
      },
    };
  });
}

export function presenceDays(periods: Period[], interval: Interval): Bars {
  return periods.map((p) => ({
    ...named(p, interval),
    values: {
      present: p.metrics.present_days,
      leave: p.metrics.leave_days,
      absent: p.metrics.absent_days,
    },
  }));
}

/** Whole hours for the axis, in steps that leave room between the lines. */
export function hourTicks(bars: Bars) {
  const longest = Math.max(
    ...bars.map((bar) => Object.values(bar.values).reduce((sum, value) => sum + value, 0)),
    HOUR,
  );
  const step = (longest > 12 * HOUR ? 4 : longest > 4 * HOUR ? 2 : 1) * HOUR;
  return Array.from({ length: Math.ceil(longest / step) + 1 }, (_, i) => i * step);
}
