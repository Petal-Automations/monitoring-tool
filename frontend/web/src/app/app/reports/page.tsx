"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { DepartmentField, TeamField } from "@/components/day-field";
import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { PeriodFields } from "@/components/period-fields";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type Permission, type Report } from "@/lib/api";
import { formatDateTime, formatDay } from "@/lib/format";
import { daysOf } from "@/lib/period";
import { useSession } from "@/lib/session";
import { today } from "@/lib/time";
import { useOrgAction } from "@/lib/use-org";

type Kind = { label: string; about: string; permission: Permission };

const KINDS: Record<Report["kind"], Kind> = {
  attendance: {
    label: "Attendance",
    about: "Each person's days, with first and last activity, breaks and late arrivals.",
    permission: "attendance.read",
  },
  working_hours: {
    label: "Working hours",
    about: "Planned and worked hours of each person in the period.",
    permission: "attendance.read",
  },
  active_idle: {
    label: "Active and idle time",
    about: "Time with and without keyboard or mouse input, for each person.",
    permission: "attendance.read",
  },
  overtime: {
    label: "Overtime",
    about: "Days on which someone worked longer than planned.",
    permission: "attendance.read",
  },
  teams: {
    label: "Teams",
    about: "Attendance and hours of each team.",
    permission: "attendance.read",
  },
  departments: {
    label: "Departments",
    about: "Attendance and hours of each department.",
    permission: "attendance.read",
  },
  applications: {
    label: "Programs",
    about: "How long each program was in front, with its category.",
    permission: "activity.read",
  },
  websites: {
    label: "Websites",
    about: "How long each website was in front, with its category.",
    permission: "activity.read",
  },
  screenshots: {
    label: "Screenshots",
    about: "A list of the pictures and how often they were opened, without the pictures.",
    permission: "screenshots.read",
  },
  devices: {
    label: "Computers",
    about: "The status of every linked computer at this moment.",
    permission: "devices.read",
  },
  subscription: {
    label: "Subscription usage",
    about: "Active employees, seats and storage of the whole organization on each day.",
    permission: "billing.read",
  },
};

const ERRORS: Record<string, string> = {
  too_many_rows: "Too many rows. Choose fewer days or one team, or CSV instead of PDF.",
  took_too_long: "It took too long. Choose fewer days or one team.",
  permission_denied: "You may no longer see this data.",
  unavailable: "The report service was not reachable. Please try again.",
};

export default function ReportsPage() {
  return (
    <RequirePermission permission="reports.create">
      <Reports />
    </RequirePermission>
  );
}

function Reports() {
  const orgId = useSession().org.organization_id;
  const reports = useQuery({
    queryKey: [orgId, "/reports"],
    queryFn: () => api<Report[]>("/reports", { orgId }),
    refetchInterval: ({ state }) => (state.data?.some(unfinished) ? 2_000 : false),
  });
  return (
    <>
      <PageHeader
        title="Reports"
        description="Files with the data that you can see. They are made in the background, only you can download them, and they are deleted after 7 days."
      />
      <div className="grid grid-cols-1 gap-6">
        <NewReport />
        <LoadState query={reports}>{(rows) => <ReportList rows={rows} />}</LoadState>
      </div>
    </>
  );
}

const unfinished = (report: Report) => ["waiting", "running"].includes(report.status);

function NewReport() {
  const { can } = useSession();
  const allowed = (Object.keys(KINDS) as Report["kind"][]).filter((k) => can(KINDS[k].permission));
  const [kind, setKind] = useState(allowed[0]);
  const [format, setFormat] = useState<Report["format"]>("csv");
  const [days, setDays] = useState(() => daysOf("last_month", today()));
  const [team, setTeam] = useState("");
  const [department, setDepartment] = useState("");
  const start = useOrgAction();
  if (!kind) return <p>Your role has no access to data for a report.</p>;
  // The status of computers is about now.
  const period = kind === "devices" ? { first_day: today(), last_day: today() } : days;
  const body = {
    kind,
    format,
    ...period,
    team_id: (kind !== "subscription" && team) || null,
    department_id: (kind !== "subscription" && department) || null,
  };
  return (
    <Panel className="p-5" aria-label="New report">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          start.mutate({ method: "POST", path: "/reports", body, message: "Report started" });
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SelectField
            label="Report"
            value={kind}
            onChange={(event) => setKind(event.target.value as Report["kind"])}
          >
            {allowed.map((k) => (
              <option key={k} value={k}>
                {KINDS[k].label}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="File"
            value={format}
            onChange={(event) => setFormat(event.target.value as Report["format"])}
          >
            <option value="csv">CSV, for spreadsheets</option>
            <option value="pdf">PDF, for reading and printing</option>
          </SelectField>
          {kind !== "devices" && (
            <PeriodFields initial="last_month" days={days} onChange={setDays} />
          )}
          {kind !== "subscription" && (
            <>
              <TeamField value={team} onChange={setTeam} />
              <DepartmentField value={department} onChange={setDepartment} />
            </>
          )}
        </div>
        <p className="mt-4 text-muted">{KINDS[kind].about}</p>
        <Button type="submit" className="mt-4" disabled={start.isPending}>
          Make report
        </Button>
      </form>
    </Panel>
  );
}

function ReportList({ rows }: { rows: Report[] }) {
  const orgId = useSession().org.organization_id;
  const download = useMutation({
    mutationFn: (id: string) =>
      api<{ url: string }>(`/reports/${id}/download`, { method: "POST", orgId }),
    // The address makes the browser save the file, so this page stays open.
    onSuccess: ({ url }) => window.location.assign(url),
    onError: (error) => toast.error(error.message),
  });
  if (rows.length === 0) {
    return (
      <Panel className="px-5 py-10 text-center text-muted">You have not made a report yet.</Panel>
    );
  }
  return (
    <Panel aria-label="Your reports">
      <ul className="divide-y divide-line">
        {rows.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-x-6 gap-y-3 px-5 py-4">
            <div className="min-w-56 flex-1">
              <p className="font-medium">
                {KINDS[r.kind].label} <span className="text-muted">{r.format.toUpperCase()}</span>
              </p>
              <p className="text-sm text-muted">{describe(r)}</p>
            </div>
            <p role="status" className="min-w-40 text-sm">
              <State report={r} />
            </p>
            <div className="flex min-w-44 justify-end gap-2">
              {r.status === "ready" && (
                <Button
                  size="sm"
                  aria-label={`Download ${KINDS[r.kind].label}`}
                  disabled={download.isPending}
                  onClick={() => download.mutate(r.id)}
                >
                  Download
                </Button>
              )}
              {!unfinished(r) && (
                <DeleteButton
                  path={`/reports/${r.id}`}
                  label={`Delete ${KINDS[r.kind].label}`}
                  message="Report deleted"
                />
              )}
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function describe({ filters: f, created_at }: Report) {
  const days =
    f.first_day === f.last_day
      ? formatDay(f.first_day)
      : `${formatDay(f.first_day)} to ${formatDay(f.last_day)}`;
  const part = [f.team_id && "one team", f.department_id && "one department"].filter(Boolean);
  return [days, ...part, `made ${formatDateTime(created_at)}`].join(", ");
}

function State({ report }: { report: Report }) {
  if (report.status === "waiting") return "Waiting to start…";
  if (report.status === "running") return "Being made…";
  if (report.status === "failed") {
    return (
      <span className="text-danger">
        {ERRORS[report.error ?? ""] ?? "Something went wrong. Please try again."}
      </span>
    );
  }
  const rows = report.row_count ?? 0;
  return (
    <span className="tabular-nums text-muted">
      {rows.toLocaleString("en-IN")} {rows === 1 ? "row" : "rows"}, {size(report.size_bytes ?? 0)}
    </span>
  );
}

function size(bytes: number) {
  return bytes < 1_000_000
    ? `${Math.max(1, Math.round(bytes / 1000))} KB`
    : `${(bytes / 1_000_000).toFixed(1)} MB`;
}
