"use client";

import { LoadState } from "@/components/load-state";
import { Badge } from "@/components/ui/feedback";
import type { AiResult, InsightDetail } from "@/lib/api";
import { useOrgQuery } from "@/lib/use-org";

const NOTES: Record<string, string> = {
  day_not_over: "The days include today, which is not over yet.",
  usage_names_hidden: "Names of programs and websites were not sent, only categories.",
  largest_teams_only: "Only the 12 largest teams were compared.",
  more_rows: "There were more rows than the ones listed below.",
};

const WHY_NOT: Record<NonNullable<AiResult["why_not"]>, string> = {
  not_recorded: "WorkPulse does not record anything that answers this question.",
  unknown_name: "The question names a team or person that you cannot see here.",
  personnel_decision:
    "WorkPulse does not judge people. Decisions about hiring, pay or discipline need a person who knows the whole situation.",
  unclear: "The question was not clear. Name the days, the team or the measure that you mean.",
};

export function Answer({ id }: { id: string }) {
  const detail = useOrgQuery<InsightDetail>(`/ai/insights/${id}`);
  return (
    <div className="mt-4">
      <LoadState query={detail}>
        {({ result, model }) => result && <Statements result={result} model={model} />}
      </LoadState>
    </div>
  );
}

function Statements({ result, model }: { result: AiResult; model: string | null }) {
  if (result.why_not) return <p>{WHY_NOT[result.why_not]}</p>;
  const facts = new Map(result.facts.map((fact) => [fact.id, fact]));
  return (
    <div className="grid gap-5">
      <p className="text-sm text-muted">About {result.about}</p>
      <ul className="grid gap-5">
        {result.statements.map((statement, index) => (
          <li key={index} className="max-w-prose">
            <p>
              {statement.role === "uncertain" && <Badge>Uncertain</Badge>}
              {statement.role === "suggestion" && <Badge tone="brand">Suggestion</Badge>}{" "}
              {statement.text}
            </p>
            <ul aria-label="Based on" className="mt-1.5 grid gap-0.5 border-l-2 border-line pl-3">
              {statement.facts.map((id) => (
                <li key={id} className="text-sm text-muted">
                  {facts.get(id)?.label}:{" "}
                  <span className="tabular-nums text-ink">{facts.get(id)?.value}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      <div className="grid gap-1 text-sm text-muted">
        {result.notes.map((note) => (
          <p key={note}>{NOTES[note]}</p>
        ))}
        {result.removed > 0 && (
          <p>
            {result.removed === 1 ? "1 statement was" : `${result.removed} statements were`} left
            out, because the numbers did not match your data.
          </p>
        )}
        <p>
          Written by {model}. WorkPulse compared every number with your data, but not the wording.
        </p>
      </div>
      <details>
        <summary className="cursor-pointer text-sm font-medium">
          All {result.facts.length} numbers that were sent
        </summary>
        <table className="mt-3 w-full text-left text-sm">
          <thead>
            <tr className="border-b border-line text-muted">
              <th className="py-1.5 pr-4 font-medium">What</th>
              <th className="py-1.5 font-medium">Value</th>
            </tr>
          </thead>
          <tbody>
            {result.facts.map((fact) => (
              <tr key={fact.id} className="border-b border-line last:border-0">
                <td className="py-1.5 pr-4">{fact.label}</td>
                <td className="py-1.5 tabular-nums">{fact.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
