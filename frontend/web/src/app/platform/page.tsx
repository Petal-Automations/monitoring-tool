"use client";

import { LoadState } from "@/components/load-state";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { Schemas } from "@/lib/api";
import { formatMoney, formatStorage } from "@/lib/money";
import { usePlatformQuery } from "@/lib/use-platform";
import { PLAN_STATUS } from "./labels";

type Figure = { label: string; value: string; note?: string };

export default function PlatformOverview() {
  const overview = usePlatformQuery<Schemas["Overview"]>("/overview");
  return (
    <>
      <PageHeader
        title="Overview"
        description="All organizations together. Nothing about the work of single people is shown in this area."
      />
      <LoadState query={overview}>{(found) => <Overview found={found} />}</LoadState>
    </>
  );
}

function Overview({ found: { totals, plans, monthly_income } }: { found: Schemas["Overview"] }) {
  const count = (value: number) => value.toLocaleString("en-IN");
  const use: Figure[] = [
    {
      label: "Organizations",
      value: count(totals.organizations),
      note: `${count(totals.new_organizations)} new in 30 days, ${count(totals.suspended)} suspended`,
    },
    { label: "Accounts", value: count(totals.users) },
    { label: "Active employees", value: count(totals.employees) },
    {
      label: "Linked computers",
      value: count(totals.devices),
      note: `${count(totals.connected)} in contact now`,
    },
    { label: "Storage", value: formatStorage(totals.storage_bytes) },
  ];
  const states = Object.keys(PLAN_STATUS) as (keyof typeof PLAN_STATUS)[];
  const money: Figure[] = [
    {
      label: "Income in a month",
      value: monthly_income.map((i) => formatMoney(i.amount, i.currency)).join(" + ") || "None",
      note: "From paid plans, before tax and fees",
    },
    ...states
      .filter((state) => plans[state])
      .map((state) => ({ label: PLAN_STATUS[state], value: count(plans[state] ?? 0) })),
  ];
  return (
    <div className="grid grid-cols-1 gap-8">
      <Figures title="Use" figures={use} />
      <Figures title="Plans" figures={money} />
    </div>
  );
}

function Figures({ title, figures }: { title: string; figures: Figure[] }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-3 text-lg font-semibold tracking-tight">{title}</h2>
      <Panel>
        <dl className="grid overflow-hidden rounded-xl sm:grid-cols-2 lg:grid-cols-3">
          {figures.map((figure) => (
            <div
              key={figure.label}
              className="-mb-px -mr-px border-b border-r border-line px-5 py-4"
            >
              <dt className="text-sm text-muted">{figure.label}</dt>
              <dd className="mt-1 text-2xl font-semibold tabular-nums">{figure.value}</dd>
              {figure.note && <dd className="mt-0.5 text-sm text-muted">{figure.note}</dd>}
            </div>
          ))}
        </dl>
      </Panel>
    </section>
  );
}
