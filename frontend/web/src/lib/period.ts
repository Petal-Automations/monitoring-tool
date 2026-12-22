import { addDays } from "./time";

export const PERIODS = {
  "1": "Yesterday",
  "7": "Last 7 days",
  "28": "Last 4 weeks",
  "91": "Last 13 weeks",
  "364": "Last 52 weeks",
  month: "This month",
  last_month: "Last month",
  custom: "Other days",
} as const;

export type PeriodName = keyof typeof PERIODS;
export type Days = { first_day: string; last_day: string };
export type Interval = "day" | "week" | "month";

/**
 * The days of a named period.
 *
 * "Last" periods end yesterday, because a day that still runs would pull every average down. They
 * are whole weeks, so the days before them have the same weekdays.
 */
export function daysOf(name: Exclude<PeriodName, "custom">, today: string): Days {
  const firstOfMonth = `${today.slice(0, 8)}01`;
  if (name === "month") return { first_day: firstOfMonth, last_day: today };
  if (name === "last_month") {
    const last_day = addDays(firstOfMonth, -1);
    return { first_day: `${last_day.slice(0, 8)}01`, last_day };
  }
  return { first_day: addDays(today, -Number(name)), last_day: addDays(today, -1) };
}

export function countDays({ first_day, last_day }: Days) {
  return (Date.parse(last_day) - Date.parse(first_day)) / 86_400_000 + 1;
}

/** Few enough bars to read. */
export function intervalFor(days: Days): Interval {
  const count = countDays(days);
  return count <= 31 ? "day" : count <= 183 ? "week" : "month";
}
