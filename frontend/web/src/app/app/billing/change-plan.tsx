"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { IntervalField, PlanCards } from "@/components/plan-cards";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { EVERY, formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useOrgAction } from "@/lib/use-org";
import { onDay } from "./status";

type Change = Schemas["ChangeIn"];

export function ChangePlan({ current }: { current: Schemas["SubscriptionOut"] }) {
  const paying = current.status === "active" || current.status === "past_due";
  const [plan, setPlan] = useState<string | null>(null);
  const [interval, setInterval] = useState<Schemas["Interval"]>(current.interval ?? "month");
  const [seats, setSeats] = useState(
    String((paying && current.seats.limit) || Math.max(current.seats.used, 1)),
  );
  const plans = useQuery({
    queryKey: ["plans"],
    queryFn: () => api<Schemas["PlanOut"][]>("/billing/plans"),
  });
  const count = Number(seats);
  const valid = Number.isInteger(count) && count >= 1;
  return (
    <section aria-label="Choose a plan">
      <h2 className="text-lg font-semibold tracking-tight">
        {paying ? "Change the plan" : "Choose a plan"}
      </h2>
      <div className="mb-5 mt-3 grid max-w-md items-start gap-4 sm:grid-cols-2">
        <TextField
          label="Employees"
          type="number"
          min={Math.max(current.seats.used, 1)}
          value={seats}
          onChange={(event) => setSeats(event.target.value)}
          error={valid ? undefined : "Enter a whole number"}
          hint={`Active now: ${current.seats.used}`}
        />
        <IntervalField value={interval} onChange={setInterval} />
      </div>
      <LoadState query={plans}>
        {(list) => (
          <PlanCards
            plans={list}
            interval={interval}
            marked={plan ?? (paying ? current.plan : null)}
            action={(p) =>
              p.prices.length > 0 ? (
                <Button
                  variant={p.key === plan ? "primary" : "secondary"}
                  aria-pressed={p.key === plan}
                  className="w-full"
                  onClick={() => setPlan(p.key)}
                >
                  Choose {p.name}
                </Button>
              ) : (
                <p className="text-sm text-muted">Agreed with you for large organizations.</p>
              )
            }
          />
        )}
      </LoadState>
      {plan && valid && <Confirm change={{ plan, interval, seats: count }} />}
    </section>
  );
}

function Confirm({ change }: { change: Change }) {
  const orgId = useSession().org.organization_id;
  const quote = useQuery({
    queryKey: [orgId, "/billing/quote", change],
    queryFn: () =>
      api<Schemas["QuoteOut"]>("/billing/quote", { method: "POST", orgId, body: change }),
    retry: false,
  });
  const checkout = useOrgAction();
  if (quote.isError) {
    return (
      <div className="mt-5">
        <Notice tone="danger">{quote.error.message}</Notice>
      </div>
    );
  }
  if (!quote.data) return <p className="mt-5">Calculating…</p>;
  const { due_now, recurring, currency, interval, starts_at, immediate } = quote.data;
  const regular = `${formatMoney(recurring, currency)} ${EVERY[interval]}`;
  return (
    <Panel className="mt-5 p-5" aria-label="What it costs">
      <p className="text-lg font-semibold tabular-nums">
        {due_now ? `${formatMoney(due_now, currency)} now` : "Nothing now"}
      </p>
      <p className="mt-1 max-w-prose text-muted">
        {!starts_at && `Then ${regular}, until you cancel. It starts right after your payment.`}
        {starts_at &&
          immediate &&
          `That is the difference for the time until ${onDay(starts_at)}, which you have paid for already. Then ${regular}. The change works right after your payment.`}
        {starts_at &&
          !immediate &&
          `Your current plan stays until ${onDay(starts_at)}, because it is paid for. Then the new one starts, for ${regular}.`}{" "}
        You approve it on the page of the payment provider, which may charge a small amount to check
        your card and return it.
      </p>
      <Button
        className="mt-4"
        disabled={checkout.isPending}
        onClick={() =>
          checkout.mutate({
            method: "POST",
            path: "/billing/checkout",
            body: change,
            message: "The payment page is ready",
          })
        }
      >
        Continue to payment
      </Button>
    </Panel>
  );
}
