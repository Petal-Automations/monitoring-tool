"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { DepartmentField, TeamField } from "@/components/day-field";
import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { PeriodFields } from "@/components/period-fields";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type AiSettings, type Insight } from "@/lib/api";
import { formatDateTime, formatDay } from "@/lib/format";
import { daysOf } from "@/lib/period";
import { useSession } from "@/lib/session";
import { today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { Answer } from "./answer";
import { Consent, WhatIsSent } from "./consent";

const EXAMPLES = [
  "Summarize attendance yesterday.",
  "Which teams had the highest idle time last week?",
  "Show employees with repeated late arrivals this month.",
  "Compare this week's attendance with last week.",
];

const ERRORS: Record<string, string> = {
  provider_setup: "The AI provider refused the request. Your administrator has to check its setup.",
  provider_busy: "The AI provider is not reachable or busy. Try again in a few minutes.",
  refused: "The AI provider declined to answer this.",
  bad_output: "The AI provider sent an answer that could not be read. Please try again.",
  not_confirmed: "No statement matched your data, so nothing is shown. Please try again.",
  no_data: "There is no data for these days and people.",
  unknown_name: "The question names a team or person that you cannot see here.",
  ambiguous_name: "More than one person has this name. Write the full name.",
  invalid_range: "The question is about days that cannot be shown. Name at most one year.",
  range_too_large: "This is too much data at once. Ask about fewer days or one team.",
  took_too_long: "It took too long. Ask about fewer days or one team.",
  permission_denied: "You may no longer see this data.",
  ai_disabled: "Your organization has turned AI off.",
  ai_limit: "The AI allowance of your organization for this month is used up.",
  unavailable: "The service was not reachable. Please try again.",
};

export default function AiPage() {
  return (
    <RequirePermission permission="ai.use">
      <RequirePermission permission="attendance.read">
        <Ai />
      </RequirePermission>
    </RequirePermission>
  );
}

function Ai() {
  const settings = useOrgQuery<AiSettings>("/ai/settings");
  return (
    <>
      <PageHeader
        title="AI summaries"
        description="Short texts about attendance and computer use. Every statement shows the numbers behind it. Active time is not productivity, so never decide about a person from these texts alone."
      />
      <LoadState query={settings}>
        {(current) => (
          <div className="grid grid-cols-1 gap-6">
            {current.enabled ? <Ask /> : <Consent settings={current} />}
            <Insights />
            {current.enabled && <WhatIsSent settings={current} />}
          </div>
        )}
      </LoadState>
    </>
  );
}

function Ask() {
  const orgId = useSession().org.organization_id;
  const queryClient = useQueryClient();
  const [question, setQuestion] = useState("");
  const [days, setDays] = useState(() => daysOf("7", today()));
  const [team, setTeam] = useState("");
  const [department, setDepartment] = useState("");
  const [pending, setPending] = useState(false);

  const start = async (event: FormEvent, body: object) => {
    event.preventDefault();
    setPending(true);
    try {
      await api<Insight>("/ai/insights", { method: "POST", orgId, body });
      setQuestion("");
      await queryClient.invalidateQueries({ queryKey: [orgId, "/ai/insights"] });
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setPending(false);
    }
  };
  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">
      <Panel className="p-5" aria-label="Ask a question">
        <form className="grid gap-4" onSubmit={(event) => start(event, { question })}>
          <TextField
            label="Your question"
            value={question}
            required
            minLength={5}
            maxLength={500}
            hint="Write full names. They are replaced with codes before anything is sent."
            onChange={(event) => setQuestion(event.target.value)}
          />
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                className="rounded-md border border-line px-2.5 py-1 text-left text-sm text-muted hover:bg-canvas hover:text-ink"
                onClick={() => setQuestion(example)}
              >
                {example}
              </button>
            ))}
          </div>
          <Button type="submit" className="justify-self-start" disabled={pending}>
            Ask
          </Button>
        </form>
      </Panel>
      <Panel className="p-5" aria-label="New summary">
        <form
          className="grid gap-4"
          onSubmit={(event) =>
            start(event, {
              summary: { ...days, team_id: team || null, department_id: department || null },
            })
          }
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <PeriodFields initial="7" days={days} onChange={setDays} />
            <TeamField value={team} onChange={setTeam} />
            <DepartmentField value={department} onChange={setDepartment} />
          </div>
          <Button type="submit" className="justify-self-start" disabled={pending}>
            Write summary
          </Button>
        </form>
      </Panel>
    </div>
  );
}

const unfinished = (insight: Insight) => ["waiting", "running"].includes(insight.status);

function Insights() {
  const orgId = useSession().org.organization_id;
  const insights = useQuery({
    queryKey: [orgId, "/ai/insights"],
    queryFn: () => api<Insight[]>("/ai/insights", { orgId }),
    refetchInterval: ({ state }) => (state.data?.some(unfinished) ? 2_000 : false),
  });
  return (
    <LoadState query={insights}>
      {(rows) =>
        rows.length === 0 ? null : (
          <Panel aria-label="Your summaries">
            <ul className="divide-y divide-line">
              {rows.map((row, index) => (
                <Item key={row.id} insight={row} newest={index === 0} />
              ))}
            </ul>
          </Panel>
        )
      }
    </LoadState>
  );
}

function Item({ insight, newest }: { insight: Insight; newest: boolean }) {
  // The newest one is open until the person decides otherwise.
  const [chosen, setChosen] = useState<boolean>();
  const open = chosen ?? newest;
  const title = insight.question ?? describe(insight);
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-2">
        <div className="min-w-56 flex-1">
          <h2 className="font-medium">{title}</h2>
          <p className="text-sm text-muted">{formatDateTime(insight.created_at)}</p>
        </div>
        {!unfinished(insight) && (
          <div className="flex gap-2">
            {insight.status === "ready" && (
              <Button
                size="sm"
                variant="secondary"
                aria-expanded={open}
                aria-label={`${open ? "Close" : "Open"} ${title}`}
                onClick={() => setChosen(!open)}
              >
                {open ? "Close" : "Open"}
              </Button>
            )}
            <DeleteButton
              path={`/ai/insights/${insight.id}`}
              label={`Delete ${title}`}
              message="Summary deleted"
            />
          </div>
        )}
      </div>
      {unfinished(insight) && (
        <p role="status" className="mt-2 text-muted">
          Reading the numbers and writing. This can take a minute…
        </p>
      )}
      {insight.status === "failed" && (
        <p className="mt-2 text-danger">
          {ERRORS[insight.error ?? ""] ?? "Something went wrong. Please try again."}
        </p>
      )}
      {insight.status === "ready" && open && <Answer id={insight.id} />}
    </li>
  );
}

function describe({ filters }: Insight) {
  if (!filters) return "Summary";
  const { first_day, last_day, team_id, department_id } = filters;
  const days =
    first_day === last_day
      ? formatDay(first_day)
      : `${formatDay(first_day)} to ${formatDay(last_day)}`;
  const part = [team_id && "one team", department_id && "one department"].filter(Boolean);
  return ["Summary of " + days, ...part].join(", ");
}
