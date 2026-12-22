"use client";

import { useState } from "react";

import { DepartmentField, TeamField } from "@/components/day-field";
import { LoadState } from "@/components/load-state";
import { PeriodFields } from "@/components/period-fields";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/feedback";
import { controlStyles } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { Category, CategoryRule, CategoryTotal, UsageAnalytics } from "@/lib/api";
import { daysOf } from "@/lib/period";
import { useSession } from "@/lib/session";
import { formatDuration, today } from "@/lib/time";
import { useOrgAction, useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";
import { CategoriesDialog, RATINGS } from "./categories-dialog";

export default function ActivityPage() {
  return (
    <RequirePermission permission="activity.read">
      <Activity />
    </RequirePermission>
  );
}

function Activity() {
  const { can } = useSession();
  const [days, setDays] = useState(() => daysOf("7", today()));
  const [team_id, setTeam] = useState("");
  const [department_id, setDepartment] = useState("");
  const [editing, setEditing] = useState(false);
  const scope = { ...days, team_id, department_id };
  const totals = useOrgQuery<CategoryTotal[]>("/analytics/categories", scope);
  const categories = useOrgQuery<Category[]>("/categories");
  return (
    <>
      <PageHeader
        title="Activity"
        description="How long programs and websites were in front while people were active. Your organization decides what each category means."
        action={
          can("categories.manage") && (
            <Button variant="secondary" onClick={() => setEditing(true)}>
              Edit categories
            </Button>
          )
        }
      />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <PeriodFields initial="7" days={days} onChange={setDays} />
        <TeamField value={team_id} onChange={setTeam} />
        <DepartmentField value={department_id} onChange={setDepartment} />
      </div>
      <div className="grid grid-cols-1 gap-6">
        <LoadState query={totals}>{(rows) => <Categories rows={rows} />}</LoadState>
        <LoadState query={categories}>
          {(known) => (
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <Usage title="Programs" kind="application" scope={scope} categories={known} />
              <Usage title="Websites" kind="website" scope={scope} categories={known} />
            </div>
          )}
        </LoadState>
      </div>
      {editing && categories.data && (
        <CategoriesDialog categories={categories.data} onClose={() => setEditing(false)} />
      )}
    </>
  );
}

function Categories({ rows }: { rows: CategoryTotal[] }) {
  const all = rows.reduce((sum, row) => sum + row.seconds, 0);
  const most = Math.max(...rows.map((row) => row.seconds));
  return (
    <Panel className="p-5" aria-label="Categories">
      <h2 className="font-semibold">Categories</h2>
      <p className="mt-1 text-sm text-muted">
        Time in a browser counts for the website when websites are recorded, so nothing counts
        twice.
      </p>
      {rows.length === 0 ? (
        <p className="mt-3 text-muted">Nothing was recorded in this period.</p>
      ) : (
        <ul className="mt-4 grid gap-x-10 gap-y-3 lg:grid-cols-2">
          {rows.map((row) => (
            <li key={row.category_id ?? "none"}>
              <div className="flex justify-between gap-4">
                <span className="flex flex-wrap items-center gap-2">
                  {row.name ?? "Unclassified"}
                  {row.rating && <Badge>{RATINGS[row.rating]}</Badge>}
                </span>
                <span className="shrink-0 tabular-nums text-muted">
                  {formatDuration(row.seconds)}, {Math.round((row.seconds / all) * 100)}%
                </span>
              </div>
              <Bar part={row.seconds / most} muted={row.category_id === null} />
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Bar({ part, muted }: { part: number; muted?: boolean }) {
  return (
    <div
      aria-hidden
      className={cn("mt-1 h-1.5 rounded-r-full", muted ? "bg-[#8fa3a8]" : "bg-brand")}
      style={{ width: `max(3px, ${part * 100}%)` }}
    />
  );
}

const SHOWN = 25;

function Usage(props: {
  title: string;
  kind: CategoryRule["kind"];
  scope: Record<string, string>;
  categories: Category[];
}) {
  const [all, setAll] = useState(false);
  const usage = useOrgQuery<UsageAnalytics>("/analytics/usage", {
    ...props.scope,
    kind: props.kind,
  });
  return (
    <LoadState query={usage}>
      {(data) => (
        <Panel className="p-5" aria-label={props.title}>
          <h2 className="font-semibold">{props.title}</h2>
          {data.rows.length === 0 ? (
            <p className="mt-2 text-muted">Nothing was recorded.</p>
          ) : (
            <ul className="mt-3 grid gap-4">
              {(all ? data.rows : data.rows.slice(0, SHOWN)).map((row) => (
                <li key={row.name}>
                  <div className="flex items-center justify-between gap-4">
                    <span className="min-w-0 [overflow-wrap:anywhere]">{row.name}</span>
                    <CategoryOf {...row} kind={props.kind} categories={props.categories} />
                  </div>
                  <p className="text-sm tabular-nums text-muted">
                    {formatDuration(row.seconds)}, {row.employees}{" "}
                    {row.employees === 1 ? "person" : "people"}
                  </p>
                  <Bar part={row.seconds / data.rows[0].seconds} muted={!row.category_id} />
                </li>
              ))}
            </ul>
          )}
          {!all && data.rows.length > SHOWN && (
            <Button variant="secondary" size="sm" className="mt-4" onClick={() => setAll(true)}>
              Show {data.rows.length}
            </Button>
          )}
          {all && data.count > data.rows.length && (
            <p className="mt-4 text-sm text-muted">
              {data.count - data.rows.length} more with less time are in the report.
            </p>
          )}
        </Panel>
      )}
    </LoadState>
  );
}

/** A choice for those who decide about categories, and the name for everyone else. */
function CategoryOf({
  name,
  kind,
  category_id,
  categories,
}: {
  name: string;
  kind: CategoryRule["kind"];
  category_id: string | null;
  categories: Category[];
}) {
  const { can } = useSession();
  const change = useOrgAction();
  if (!can("categories.manage")) {
    const found = categories.find((c) => c.id === category_id);
    return <Badge>{found?.name ?? "Unclassified"}</Badge>;
  }
  return (
    <select
      aria-label={`Category of ${name}`}
      className={cn(controlStyles, "h-8 w-40 shrink-0 px-2 text-sm")}
      value={category_id ?? ""}
      disabled={change.isPending}
      onChange={(event) =>
        change.mutate({
          method: "POST",
          path: "/categories/rules",
          body: { kind, name, category_id: event.target.value || null },
          message: `${name} moved`,
        })
      }
    >
      <option value="">Unclassified</option>
      {categories.map((c) => (
        <option key={c.id} value={c.id}>
          {c.name}
        </option>
      ))}
    </select>
  );
}
