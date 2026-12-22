"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Panel } from "@/components/ui/panel";
import type { Schemas } from "@/lib/api";
import { useOrgAction } from "@/lib/use-org";
import { onDay } from "./status";

export function Coming({ next }: { next: Schemas["NextOut"] }) {
  const plan = `${next.plan_name} for ${next.seats} employees`;
  if (next.status === "scheduled") {
    return (
      <Panel className="p-5" aria-label="Next plan">
        <h2 className="font-semibold">Next: {plan}</h2>
        <p className="mt-1 text-muted">
          It starts on {onDay(next.starts_at)}, when the time that you have paid for ends.
        </p>
      </Panel>
    );
  }
  return (
    <Panel className="border-brand p-5" aria-label="Open payment">
      <h2 className="font-semibold">Waiting for your payment: {plan}</h2>
      <p className="mt-1 max-w-prose text-muted" role="status">
        Pay on the page of the payment provider. This page changes by itself when the provider has
        confirmed the payment, which can take a few minutes. Until then, nothing changes.
      </p>
      {next.checkout_url && (
        <Button asChild className="mt-4">
          <a href={next.checkout_url} target="_blank" rel="noreferrer">
            Open the payment page
          </a>
        </Button>
      )}
    </Panel>
  );
}

export function CancelRenewal({ until }: { until: string | null }) {
  const [open, setOpen] = useState(false);
  const cancel = useOrgAction(() => setOpen(false));
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        Cancel renewal
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Cancel the renewal?"
        description={`Everything works until ${onDay(until)}. After that, nothing new is recorded. A payment that failed is not tried again.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setOpen(false)}>
            Keep the subscription
          </Button>
          <Button
            variant="danger"
            disabled={cancel.isPending}
            onClick={() =>
              cancel.mutate({
                method: "POST",
                path: "/billing/cancel",
                message: "The subscription will not be renewed",
              })
            }
          >
            Cancel renewal
          </Button>
        </div>
      </Dialog>
    </>
  );
}
