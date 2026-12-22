"use client";

import { useState } from "react";

import { TeamField } from "@/components/day-field";
import { UsageList } from "@/components/day-view";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { SelectField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import type { UsageTotal } from "@/lib/api";
import { addDays, today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";

export default function ActivityPage() {
  return (
    <RequirePermission permission="activity.read">
      <Activity />
    </RequirePermission>
  );
}

function Activity() {
  const [days, setDays] = useState(7);
  const [teamId, setTeamId] = useState("");
  const last = today();
  const query = { first_day: addDays(last, 1 - days), last_day: last, team_id: teamId };
  const programs = useOrgQuery<UsageTotal[]>("/activity/applications", query);
  const websites = useOrgQuery<UsageTotal[]>("/activity/websites", query);
  return (
    <>
      <PageHeader
        title="Activity"
        description="How long programs and websites were in front while people were active. For one person's day, open their name under Attendance."
      />
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <SelectField
          label="Period"
          value={days}
          onChange={(event) => setDays(Number(event.target.value))}
        >
          <option value={1}>Today</option>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
        </SelectField>
        <TeamField value={teamId} onChange={setTeamId} />
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <LoadState query={programs}>
          {(rows) => <UsageList title="Programs" rows={rows.slice(0, 25)} people />}
        </LoadState>
        <LoadState query={websites}>
          {(rows) => <UsageList title="Websites" rows={rows.slice(0, 25)} people />}
        </LoadState>
      </div>
    </>
  );
}
