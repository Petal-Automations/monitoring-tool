"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { IntervalField, PlanCards } from "@/components/plan-cards";
import { Button } from "@/components/ui/button";
import { api, type Schemas } from "@/lib/api";

export function PriceList() {
  const [interval, setInterval] = useState<Schemas["Interval"]>("month");
  const plans = useQuery({
    queryKey: ["plans"],
    queryFn: () => api<Schemas["PlanOut"][]>("/billing/plans"),
  });
  return (
    <LoadState query={plans}>
      {(list) => (
        <>
          <div className="mb-5 max-w-48">
            <IntervalField value={interval} onChange={setInterval} />
          </div>
          <PlanCards
            plans={list}
            interval={interval}
            action={(plan) =>
              plan.prices.length > 0 ? (
                <Button asChild variant="secondary" className="w-full">
                  <Link href="/register">Try it</Link>
                </Button>
              ) : (
                <p className="text-sm text-muted">Agreed with you for large organizations.</p>
              )
            }
          />
        </>
      )}
    </LoadState>
  );
}
