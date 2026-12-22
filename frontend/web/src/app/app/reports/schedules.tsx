"use client";

import Link from "next/link";
import { useState } from "react";

import { DepartmentField, TeamField } from "@/components/day-field";
import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import type { Report, ReportSchedule } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useOrgAction, useOrgQuery } from "@/lib/use-org";
import { ERRORS, KINDS } from "./kinds";

const PERIODS: Record<ReportSchedule["period"], string> = {
  day: "Every day, about the day before",
  week: "Every week, about the week before",
  month: "Every month, about the month before",
};

const WHY: Record<string, string> = {
  ...ERRORS,
  plan_feature: "Your plan does not include it.",
  subscription_ended: "Your organization has no active subscription.",
  ai_disabled: "Your organization has turned AI off.",
  ai_limit: "The AI allowance of your organization was used up.",
  ai_unavailable: "No AI provider is set up on this server.",
};

const label = (kind: ReportSchedule["kind"]) =>
  kind === "ai_summary" ? "AI summary" : KINDS[kind].label;

export function Schedules() {
  const schedules = useOrgQuery<ReportSchedule[]>("/report-schedules");
  return (
    <section aria-label="Scheduled reports">
      <h2 className="text-lg font-semibold">Scheduled reports</h2>
      <p className="mb-3 mt-1 max-w-prose text-muted">
        Made by themselves early in the morning, with what you may see on that day. You get a
        message when one is ready. You can change that under{" "}
        <Link href="/app/notifications" className="text-brand underline">
          Notifications
        </Link>
        .
      </p>
      <Panel>
        <NewSchedule />
        <LoadState query={schedules}>
          {(rows) =>
            rows.length > 0 && (
              <ul className="divide-y divide-line border-t border-line">
                {rows.map((row) => (
                  <li
                    key={row.id}
                    className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-4"
                  >
                    <div className="min-w-56 flex-1">
                      <p className="font-medium">
                        {label(row.kind)}{" "}
                        <span className="text-muted">{row.format?.toUpperCase()}</span>
                      </p>
                      <p className="text-sm text-muted">
                        {[
                          PERIODS[row.period],
                          row.team_id && "one team",
                          row.department_id && "one department",
                          `next on ${formatDateTime(row.next_run_at)}`,
                        ]
                          .filter(Boolean)
                          .join(", ")}
                      </p>
                      {row.last_error && (
                        <p className="text-sm text-danger">
                          The last one was not made.{" "}
                          {WHY[row.last_error] ?? "Something went wrong on the server."}
                        </p>
                      )}
                    </div>
                    <DeleteButton
                      path={`/report-schedules/${row.id}`}
                      label={`Delete the schedule ${label(row.kind)}`}
                      message="Schedule deleted"
                    />
                  </li>
                ))}
              </ul>
            )
          }
        </LoadState>
      </Panel>
    </section>
  );
}

function NewSchedule() {
  const { can } = useSession();
  const reports = (Object.keys(KINDS) as Report["kind"][]).filter((k) => can(KINDS[k].permission));
  const kinds: ReportSchedule["kind"][] =
    can("ai.use") && can("attendance.read") ? [...reports, "ai_summary"] : reports;
  const [kind, setKind] = useState(kinds[0]);
  const [format, setFormat] = useState<Report["format"]>("pdf");
  const [period, setPeriod] = useState<ReportSchedule["period"]>("week");
  const [team, setTeam] = useState("");
  const [department, setDepartment] = useState("");
  const create = useOrgAction();
  if (!kind) return null;
  const everyone = kind === "subscription";
  const body = {
    kind,
    format: kind === "ai_summary" ? null : format,
    period,
    team_id: (!everyone && team) || null,
    department_id: (!everyone && department) || null,
  };
  return (
    <form
      className="p-5"
      aria-label="New schedule"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate({
          method: "POST",
          path: "/report-schedules",
          body,
          message: "Report scheduled",
        });
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <SelectField
          label="Report"
          value={kind}
          onChange={(event) => setKind(event.target.value as ReportSchedule["kind"])}
        >
          {kinds.map((k) => (
            <option key={k} value={k}>
              {label(k)}
            </option>
          ))}
        </SelectField>
        {kind !== "ai_summary" && (
          <SelectField
            label="File"
            value={format}
            onChange={(event) => setFormat(event.target.value as Report["format"])}
          >
            <option value="pdf">PDF, for reading and printing</option>
            <option value="csv">CSV, for spreadsheets</option>
          </SelectField>
        )}
        <SelectField
          label="How often"
          value={period}
          onChange={(event) => setPeriod(event.target.value as ReportSchedule["period"])}
        >
          {Object.entries(PERIODS).map(([key, text]) => (
            <option key={key} value={key}>
              {text}
            </option>
          ))}
        </SelectField>
        {!everyone && (
          <>
            <TeamField value={team} onChange={setTeam} />
            <DepartmentField value={department} onChange={setDepartment} />
          </>
        )}
      </div>
      <Button type="submit" className="mt-4" disabled={create.isPending}>
        Schedule report
      </Button>
    </form>
  );
}
