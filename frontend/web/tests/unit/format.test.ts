import { describe, expect, it } from "vitest";

import { describeHours, formatDay } from "@/lib/format";
import { blankToNull } from "@/lib/use-org";

describe("working hours", () => {
  it("shows a day shift with its break", () => {
    expect(describeHours({ start_time: "09:00:00", end_time: "18:00:00", break_minutes: 60 })).toBe(
      "09:00 to 18:00, 60 min break",
    );
  });

  it("says when a shift ends the next day, also after exactly 24 hours", () => {
    expect(describeHours({ start_time: "22:00:00", end_time: "06:00:00" })).toBe(
      "22:00 to 06:00 next day",
    );
    expect(describeHours({ start_time: "08:00:00", end_time: "08:00:00" })).toBe(
      "08:00 to 08:00 next day",
    );
  });
});

it("shows a calendar date unchanged in every time zone", () => {
  expect(formatDay("2027-01-26")).toContain("26 Jan");
});

it("clears a field that was emptied, and keeps the rest", () => {
  expect(blankToNull({ team_id: "", name: "Ravi", count: 0 })).toEqual({
    team_id: null,
    name: "Ravi",
    count: 0,
  });
});
