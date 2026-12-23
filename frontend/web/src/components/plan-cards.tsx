import { Check } from "lucide-react";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/api";
import { describePlan, EVERY, formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import { SelectField } from "./ui/field";
import { Panel } from "./ui/panel";

type Plan = Schemas["PlanOut"];
type Interval = Schemas["Interval"];

export function IntervalField({
  value,
  onChange,
}: {
  value: Interval;
  onChange: (value: Interval) => void;
}) {
  return (
    <SelectField
      label="Payment"
      value={value}
      onChange={(event) => onChange(event.target.value as Interval)}
    >
      <option value="month">Every month</option>
      <option value="year">Every year</option>
    </SelectField>
  );
}

export function PlanCards({
  plans,
  interval,
  marked,
  action,
}: {
  plans: Plan[];
  interval: Interval;
  /** The key of the plan to emphasize. */
  marked?: string | null;
  action: (plan: Plan) => ReactNode;
}) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {plans.map((plan) => {
        const price = plan.prices.find((p) => p.interval === interval);
        return (
          <li key={plan.key}>
            <Panel
              aria-label={plan.name}
              className={cn(
                "flex h-full flex-col p-6",
                plan.key === marked && "border-brand ring-1 ring-brand",
              )}
            >
              <h3 className="text-lg font-semibold tracking-tight">{plan.name}</h3>
              <p className="mt-3 min-h-12">
                {price ? (
                  <>
                    <span className="text-3xl font-semibold tracking-tight tabular-nums">
                      {formatMoney(price.amount, price.currency)}
                    </span>{" "}
                    <span className="text-sm text-muted">for each employee, {EVERY[interval]}</span>
                  </>
                ) : (
                  <span className="text-2xl font-semibold">Individual</span>
                )}
              </p>
              <ul className="mb-5 mt-4 grid gap-2 text-sm">
                {describePlan(plan).map((line) => (
                  <li key={line} className="flex gap-2">
                    <Check className="mt-0.5 size-4 shrink-0 text-good" aria-hidden />
                    {line}
                  </li>
                ))}
              </ul>
              <div className="mt-auto">{action(plan)}</div>
            </Panel>
          </li>
        );
      })}
    </ul>
  );
}
