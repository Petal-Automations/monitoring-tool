import { describe, expect, it } from "vitest";

import { addDays, formatDuration, formatTime, toInstant, toLocal } from "@/lib/time";

describe("times", () => {
  it("converts between a time zone and an instant", () => {
    expect(toInstant("2026-12-22T09:30", "Asia/Kolkata")).toBe("2026-12-22T04:00:00.000Z");
    expect(toLocal("2026-12-21T20:00:00Z", "Asia/Kolkata")).toBe("2026-12-22T01:30");
    expect(formatTime("2026-12-22T00:00:00Z", "UTC")).toBe("00:00");
  });

  it("uses the offset of the day itself when the clocks change", () => {
    // Berlin leaves summer time at 01:00 UTC on this day.
    expect(toInstant("2026-10-25T00:30", "Europe/Berlin")).toBe("2026-10-24T22:30:00.000Z");
    expect(toInstant("2026-10-25T09:00", "Europe/Berlin")).toBe("2026-10-25T08:00:00.000Z");
    expect(toInstant("2026-03-29T03:30", "Europe/Berlin")).toBe("2026-03-29T01:30:00.000Z");
  });

  it("adds days across a year and shows durations", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect([20, 3600, 26_400, 3599].map(formatDuration)).toEqual([
      "0 min",
      "1 h",
      "7 h 20 min",
      "1 h",
    ]);
  });
});
