import type { Schemas } from "./api";

/** Amounts come in the smallest unit of the currency, such as paise. */
export function formatMoney(amount: number, currency: string) {
  const whole = amount % 100 === 0;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  }).format(amount / 100);
}

export function formatStorage(bytes: number) {
  const [size, unit] = bytes >= 1e9 ? [bytes / 1e9, "GB"] : [bytes / 1e6, "MB"];
  return `${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(size)} ${unit}`;
}

export const EVERY: Record<Schemas["Interval"], string> = { month: "a month", year: "a year" };

export function describePlan(plan: Schemas["PlanOut"]) {
  const count = new Intl.NumberFormat("en-IN");
  return [
    "Attendance, leave and working hours",
    "Active and idle time, programs and websites",
    "Live page and analytics",
    ...(plan.features.includes("reports") ? ["Reports as PDF and CSV"] : []),
    ...(plan.features.includes("screenshots")
      ? ["Screenshots, announced to employees, if you turn them on"]
      : []),
    ...(plan.features.includes("ai")
      ? [`AI summaries, ${count.format(plan.ai_tokens_per_seat)} tokens a month for each employee`]
      : []),
    `${formatStorage(plan.storage_mb_per_seat * 1e6)} of storage for each employee`,
  ];
}
