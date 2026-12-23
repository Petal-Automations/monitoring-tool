"use client";

import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { Schemas } from "@/lib/api";
import { EVERY, formatMoney, formatStorage } from "@/lib/money";
import { usePlatformQuery } from "@/lib/use-platform";
import { ChangeDialog } from "../change-dialog";

type Plan = Schemas["AdminPlan"];
type Feature = Schemas["Feature"];

const FEATURES: Record<Feature, string> = {
  reports: "Reports",
  screenshots: "Screenshots",
  ai: "AI summaries",
};

export default function PlansPage() {
  const plans = usePlatformQuery<Plan[]>("/plans");
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  const [pricing, setPricing] = useState<Plan | null>(null);
  return (
    <>
      <PageHeader
        title="Plans and prices"
        description="Changes to what a plan contains reach everyone who has it at once. A new price is only for new customers."
        action={<Button onClick={() => setEditing("new")}>New plan</Button>}
      />
      <LoadState query={plans}>
        {(rows) => (
          <div className="grid gap-4 lg:grid-cols-2">
            {rows.map((plan) => (
              <PlanPanel
                key={plan.key}
                plan={plan}
                onEdit={() => setEditing(plan)}
                onPrice={() => setPricing(plan)}
              />
            ))}
          </div>
        )}
      </LoadState>
      {editing && (
        <EditPlan plan={editing === "new" ? null : editing} onClose={() => setEditing(null)} />
      )}
      {pricing && <SetPrice plan={pricing} onClose={() => setPricing(null)} />}
    </>
  );
}

function PlanPanel({
  plan,
  onEdit,
  onPrice,
}: {
  plan: Plan;
  onEdit: () => void;
  onPrice: () => void;
}) {
  const prices = plan.prices.filter((p) => p.is_active);
  return (
    <Panel className="flex flex-col gap-3 p-5" aria-label={plan.name}>
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">
          {plan.name} <span className="text-sm font-normal text-muted">{plan.key}</span>
        </h2>
        <Badge tone={plan.is_public ? "brand" : "plain"}>
          {plan.is_public ? "On the price list" : "Only given individually"}
        </Badge>
      </div>
      <p className="text-muted">{plan.description}</p>
      <p className="tabular-nums">
        {prices.length > 0
          ? prices
              .map((p) => `${formatMoney(p.amount, p.currency)} ${EVERY[p.interval]}`)
              .join(", ") + " for each employee"
          : "No price"}
      </p>
      <p className="text-sm text-muted">
        {plan.features.map((f) => FEATURES[f]).join(", ") || "No extra features"}.{" "}
        {formatStorage(plan.storage_mb_per_seat * 1e6)} and{" "}
        {plan.ai_tokens_per_seat.toLocaleString("en-IN")} AI tokens a month for each employee.{" "}
        {plan.max_seats ? `Up to ${plan.max_seats} employees.` : "Any number of employees."}
      </p>
      <div className="mt-auto flex gap-2 pt-1">
        <Button
          size="sm"
          variant="secondary"
          aria-label={`Change plan ${plan.name}`}
          onClick={onEdit}
        >
          Change plan
        </Button>
        <Button
          size="sm"
          variant="secondary"
          aria-label={`Change price of ${plan.name}`}
          onClick={onPrice}
        >
          Change price
        </Button>
      </div>
    </Panel>
  );
}

function EditPlan({ plan, onClose }: { plan: Plan | null; onClose: () => void }) {
  const [key, setKey] = useState(plan?.key ?? "");
  const [values, setValues] = useState({
    name: plan?.name ?? "",
    description: plan?.description ?? "",
    position: String(plan?.position ?? 100),
    max_seats: String(plan?.max_seats ?? ""),
    storage_mb_per_seat: String(plan?.storage_mb_per_seat ?? 1000),
    ai_tokens_per_seat: String(plan?.ai_tokens_per_seat ?? 0),
  });
  const [features, setFeatures] = useState<Feature[]>(plan?.features ?? []);
  const [isPublic, setPublic] = useState(plan?.is_public ?? false);
  const field = (name: keyof typeof values) => ({
    value: values[name],
    onChange: (event: { target: { value: string } }) =>
      setValues({ ...values, [name]: event.target.value }),
  });
  const body = {
    name: values.name,
    description: values.description,
    position: Number(values.position),
    max_seats: values.max_seats === "" ? null : Number(values.max_seats),
    storage_mb_per_seat: Number(values.storage_mb_per_seat),
    ai_tokens_per_seat: Number(values.ai_tokens_per_seat),
    features,
    is_public: isPublic,
  };
  return (
    <ChangeDialog
      title={plan ? `Change ${plan.name}` : "New plan"}
      description={
        plan
          ? "Everyone who has this plan gets the change at once, also if it takes something away."
          : "Set a price afterwards. Without a price, a plan can only be given to single organizations."
      }
      confirm={plan ? "Save" : "Create plan"}
      onClose={onClose}
      change={() =>
        plan
          ? { method: "PATCH", path: `/plans/${plan.key}`, body, message: "Plan changed" }
          : { method: "POST", path: "/plans", body: { key, ...body }, message: "Plan created" }
      }
    >
      {(errors) => (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField
              label="Name"
              required
              minLength={2}
              maxLength={80}
              error={errors.name}
              {...field("name")}
            />
            {!plan && (
              <TextField
                label="Key"
                required
                pattern="[a-z][a-z0-9_]{1,39}"
                hint="Small letters, digits and _. It stays forever."
                error={errors.key}
                value={key}
                onChange={(event) => setKey(event.target.value)}
              />
            )}
            <TextField
              label="Storage for each employee (MB)"
              type="number"
              min={0}
              required
              error={errors.storage_mb_per_seat}
              {...field("storage_mb_per_seat")}
            />
            <TextField
              label="AI tokens a month for each employee"
              type="number"
              min={0}
              required
              error={errors.ai_tokens_per_seat}
              {...field("ai_tokens_per_seat")}
            />
            <TextField
              label="Most employees"
              type="number"
              min={1}
              hint="Empty means any number."
              error={errors.max_seats}
              {...field("max_seats")}
            />
            <TextField
              label="Position on the price list"
              type="number"
              min={0}
              max={1000}
              required
              error={errors.position}
              {...field("position")}
            />
          </div>
          <TextField
            label="Description"
            maxLength={300}
            error={errors.description}
            {...field("description")}
          />
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium">Contains</legend>
            {(Object.keys(FEATURES) as Feature[]).map((f) => (
              <Check
                key={f}
                label={FEATURES[f]}
                checked={features.includes(f)}
                onChange={(on) =>
                  setFeatures(on ? [...features, f] : features.filter((other) => other !== f))
                }
              />
            ))}
          </fieldset>
          <Check label="Show it on the price list" checked={isPublic} onChange={setPublic} />
        </>
      )}
    </ChangeDialog>
  );
}

function Check({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="flex items-center gap-2">
      <input
        type="checkbox"
        className="size-4 accent-brand"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      {label}
    </label>
  );
}

function SetPrice({ plan, onClose }: { plan: Plan; onClose: () => void }) {
  const [interval, setInterval] = useState<Schemas["Interval"]>("month");
  const current = plan.prices.find((p) => p.is_active && p.interval === interval);
  const [amount, setAmount] = useState("");
  const currency = current?.currency ?? "INR";
  return (
    <ChangeDialog
      title={`Price of ${plan.name}`}
      description="For each employee. Whoever already pays goes on paying the old price."
      confirm={amount === "" ? "Take off the price list" : "Set price"}
      danger={amount === ""}
      onClose={onClose}
      change={() => ({
        method: "POST",
        path: `/plans/${plan.key}/prices`,
        body: {
          interval,
          currency,
          amount: amount === "" ? null : Math.round(Number(amount) * 100),
        },
        message: amount === "" ? "The price is off the list" : "New price set",
      })}
    >
      {(errors) => (
        <>
          <SelectField
            label="Paid"
            value={interval}
            onChange={(event) => setInterval(event.target.value as Schemas["Interval"])}
          >
            <option value="month">Every month</option>
            <option value="year">Every year</option>
          </SelectField>
          <p className="text-muted">
            Now: {current ? formatMoney(current.amount, current.currency) : "no price"}
          </p>
          <TextField
            label={`New price (${currency})`}
            type="number"
            min={1}
            step="0.01"
            hint="Leave it empty to take the price off the list."
            error={errors.amount}
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </>
      )}
    </ChangeDialog>
  );
}
