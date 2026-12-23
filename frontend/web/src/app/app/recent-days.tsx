"use client";

import { LoadState } from "@/components/load-state";
import { StackedBars } from "@/components/stacked-bars";
import type { AttendanceAnalytics } from "@/lib/api";
import { addDays, formatDuration, today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { averageDay, hourTicks, TIME } from "./analytics/bars";

/** The last two weeks before today, which is not over yet and would look like a bad day. */
export function RecentDays() {
  const last = addDays(today(), -1);
  const found = useOrgQuery<AttendanceAnalytics>("/analytics/attendance", {
    first_day: addDays(last, -13),
    last_day: last,
    interval: "day",
  });
  return (
    <LoadState query={found}>
      {(data) => {
        const bars = averageDay(data.periods, "day");
        return (
          <StackedBars
            title="Average working day, last two weeks"
            description="For each person on a day when they were present"
            series={TIME}
            bars={bars}
            ticks={hourTicks(bars)}
            format={formatDuration}
          />
        );
      }}
    </LoadState>
  );
}
