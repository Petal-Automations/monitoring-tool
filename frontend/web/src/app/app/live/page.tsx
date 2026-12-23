"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useDeferredValue, useState } from "react";

import { PersonName } from "@/components/avatar";
import { DepartmentField, TeamField } from "@/components/day-field";
import { InFront, stateCount, StateDot, STATE_ORDER, STATES } from "@/components/live";
import { RequirePermission } from "@/components/require-permission";
import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type Live, type LivePerson, type Permission } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { formatDuration, formatElapsed, today } from "@/lib/time";
import { useLiveChanges } from "@/lib/use-live";
import { cn } from "@/lib/utils";

type State = LivePerson["state"];

export default function LivePage() {
  return (
    <RequirePermission permission="activity.read">
      <LivePeople />
    </RequirePermission>
  );
}

function LivePeople() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const queryClient = useQueryClient();
  const [filters, setFilters] = useState({ search: "", team_id: "", department_id: "", state: "" });
  const [page, setPage] = useState(1);
  const choose = (change: Partial<typeof filters>) => {
    setFilters({ ...filters, ...change });
    setPage(1);
  };
  const search = useDeferredValue(filters.search.trim());
  const query = { ...filters, search, page };
  const live = useQuery({
    queryKey: [orgId, "live", query],
    queryFn: () => api<Live>("/live", { orgId, query }),
    placeholderData: keepPreviousData,
    // Changes arrive by themselves. This also covers lost connections and computers that fell silent.
    refetchInterval: 30_000,
  });
  const reload = useCallback(
    () => void queryClient.invalidateQueries({ queryKey: [orgId, "live"] }),
    [queryClient, orgId],
  );
  const connection = useLiveChanges(orgId, reload);

  return (
    <>
      <PageHeader
        title="Live"
        description="What is recorded at this moment. Someone who reads on paper, makes a call or sits in a meeting can look idle."
        action={
          connection === "live" && (
            <p role="status" className="flex items-center gap-2 text-sm text-muted">
              <span aria-hidden className="relative flex size-2.5">
                <span className="absolute inset-0 animate-ping rounded-full bg-good/50" />
                <span className="size-2.5 rounded-full bg-good" />
              </span>
              Changes appear within seconds
            </p>
          )
        }
      />
      {connection === "lost" && (
        <div className="mb-5">
          <Notice tone="danger">
            The live connection is lost, so changes arrive late.
            {live.data && ` Last update ${formatDateTime(live.data.at)}.`} WorkPulse keeps trying to
            connect.
          </Notice>
        </div>
      )}
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <TextField
          label="Search"
          type="search"
          placeholder="Employee name"
          maxLength={100}
          value={filters.search}
          onChange={(event) => choose({ search: event.target.value })}
        />
        <TeamField value={filters.team_id} onChange={(team_id) => choose({ team_id })} />
        <DepartmentField
          value={filters.department_id}
          onChange={(department_id) => choose({ department_id })}
        />
      </div>
      <StateFilter
        counts={live.data?.counts}
        value={filters.state}
        onChange={(state) => choose({ state })}
      />
      <DataTable
        label="Live"
        query={live}
        rowKey={(p) => p.employee_id}
        onPage={setPage}
        empty={
          Object.values(filters).some(Boolean)
            ? "Nobody matches these filters."
            : "There are no active employees yet."
        }
        columns={[
          {
            header: "Employee",
            className: "min-w-32",
            cell: (p) => (
              <PersonName
                name={p.employee_name}
                detail={[p.team_name, p.department_name].filter(Boolean).join(", ")}
                href={detailsOf(p, can)}
              />
            ),
          },
          {
            header: "Now",
            cell: (p) => (
              <span className="flex items-center gap-2 whitespace-nowrap">
                <StateDot state={p.state} />
                {STATES[p.state].label}
              </span>
            ),
          },
          {
            header: "For",
            cell: (p) => since(p, live.data!.at),
            className: "whitespace-nowrap tabular-nums",
          },
          { header: "In front", cell: (p) => <InFront person={p} /> },
          {
            header: "Today",
            cell: (p) => !!p.attendance_seconds && formatDuration(p.attendance_seconds),
            className: "whitespace-nowrap tabular-nums",
          },
          {
            header: "Computer",
            cell: (p) =>
              p.last_seen_at && (
                <>
                  {p.device_name}
                  <span className="block text-sm text-muted">
                    seen {formatElapsed(p.last_seen_at, live.data!.at)} ago
                  </span>
                </>
              ),
            className: "whitespace-nowrap",
          },
        ]}
      />
    </>
  );
}

/** Opens the most detailed page that the viewer may see. */
function detailsOf(person: LivePerson, can: (permission: Permission) => boolean) {
  const id = person.employee_id;
  return can("employees.read")
    ? `/app/employees/details?employee=${id}`
    : can("attendance.read") && `/app/attendance/day?employee=${id}&day=${today()}`;
}

function since(person: LivePerson, now: string) {
  if (person.state === "connected") return "";
  if (person.state === "offline" && !person.since) return "no computer linked";
  return person.since && formatElapsed(person.since, now);
}

function StateFilter({
  counts,
  value,
  onChange,
}: {
  counts?: Live["counts"];
  value: string;
  onChange: (state: "" | State) => void;
}) {
  return (
    <div role="group" aria-label="Filter by state" className="mb-5 flex flex-wrap gap-2">
      {STATE_ORDER.map((state) => (
        <button
          key={state}
          type="button"
          aria-pressed={value === state}
          onClick={() => onChange(value === state ? "" : state)}
          className={cn(
            "min-w-36 flex-1 rounded-xl border bg-surface px-5 py-4 text-left shadow-card transition-colors",
            value === state ? "border-brand bg-brand-soft" : "border-line hover:border-field",
          )}
        >
          <span className="flex items-center gap-2 text-sm text-muted">
            <StateDot state={state} />
            {STATES[state].label}
          </span>
          <span className="mt-1 block text-2xl font-semibold tracking-tight tabular-nums">
            {counts ? stateCount(counts, state) : "…"}
          </span>
        </button>
      ))}
    </div>
  );
}
