import { expect, test } from "vitest";

import { countDays, daysOf, intervalFor } from "@/lib/period";

test("periods end yesterday, or follow the calendar", () => {
  expect(daysOf("7", "2026-12-22")).toEqual({ first_day: "2026-12-15", last_day: "2026-12-21" });
  expect(countDays(daysOf("28", "2026-03-01"))).toBe(28);
  expect(countDays(daysOf("364", "2026-12-22")) % 7).toBe(0);
  expect(daysOf("month", "2026-12-22")).toEqual({
    first_day: "2026-12-01",
    last_day: "2026-12-22",
  });
  expect(daysOf("last_month", "2028-03-15")).toEqual({
    first_day: "2028-02-01",
    last_day: "2028-02-29",
  });
  expect(daysOf("last_month", "2027-01-31").first_day).toBe("2026-12-01");
});

test("long periods get wider bars", () => {
  const until = (first_day: string) => intervalFor({ first_day, last_day: "2026-12-31" });
  expect(until("2026-12-01")).toBe("day");
  expect(until("2026-11-30")).toBe("week");
  expect(until("2026-01-01")).toBe("month");
});
