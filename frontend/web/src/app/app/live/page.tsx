"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback, useState } from "react";

import { TeamField } from "@/components/day-field";
import { InFront, StateDot, STATES } from "@/components/live";
import { RequirePermission } from "@/components/require-permission";
import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { SelectField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type Department, type Live, type LivePerson } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { formatElapsed, today } from "@/lib/time";
import { useLiveChanges } from "@/lib/use-live";
import { useOrgQuery } from "@/lib/use-org";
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
  const [filters, setFilters] = useState({ team_id: "", department_id: "", state: "" });
  const [page, setPage] = useState(1);
  const choose = (change: Partial<typeof filters>) => {
    setFilters({ ...filters, ...change });
    setPage(1);
  };
  const live = useQuery({
    queryKey: [orgId, "live", filters, page],
    queryFn: () => api<Live>("/live", { orgId, query: { ...filters, page } }),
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
            <p role="status" className="text-sm text-muted">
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
      {can("employees.read") && (
        <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <TeamField value={filters.team_id} onChange={(team_id) => choose({ team_id })} />
          <DepartmentField
            value={filters.department_id}
            onChange={(department_id) => choose({ department_id })}
          />
        </div>
      )}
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
            cell: (p) =>
              can("attendance.read") ? (
                <Link
                  className="font-medium text-brand underline"
                  href={`/app/attendance/day?employee=${p.employee_id}&day=${today()}`}
                >
                  {p.employee_name}
                </Link>
              ) : (
                <span className="font-medium">{p.employee_name}</span>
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
          { header: "Team", cell: (p) => p.team_name },
          { header: "Department", cell: (p) => p.department_name },
        ]}
      />
    </>
  );
}

function since(person: LivePerson, now: string) {
  if (person.state === "connected") return "";
  if (person.state !== "offline") return person.since && formatElapsed(person.since, now);
  return person.since ? `seen ${formatElapsed(person.since, now)} ago` : "no computer linked";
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
  const count = (state: State) => counts?.[state === "break" ? "on_break" : state];
  return (
    <div role="group" aria-label="Filter by state" className="mb-5 flex flex-wrap gap-2">
      {(Object.keys(STATES) as State[]).map((state) => (
        <button
          key={state}
          type="button"
          aria-pressed={value === state}
          onClick={() => onChange(value === state ? "" : state)}
          className={cn(
            "min-w-32 flex-1 rounded-lg border bg-surface px-4 py-3 text-left",
            value === state ? "border-brand bg-brand-soft" : "border-line hover:border-field",
          )}
        >
          <span className="flex items-center gap-2 text-sm text-muted">
            <StateDot state={state} />
            {STATES[state].label}
          </span>
          <span className="mt-1 block text-xl font-semibold tabular-nums">
            {count(state) ?? "…"}
          </span>
        </button>
      ))}
    </div>
  );
}

function DepartmentField({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  const departments = useOrgQuery<Department[]>("/departments");
  return (
    <SelectField
      label="Department"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">All departments</option>
      {departments.data?.map((d) => (
        <option key={d.id} value={d.id}>
          {d.name}
        </option>
      ))}
    </SelectField>
  );
}
