import type { Schemas } from "@/lib/api";
import { onDay } from "@/app/app/billing/status";

export const PLAN_STATUS: Record<Schemas["PlanState"]["status"], string> = {
  unlimited: "Not limited",
  trial: "Trial",
  granted: "Individual",
  active: "Paid",
  past_due: "Payment failed",
  ended: "No plan",
};

export const SUBSCRIPTION_STATUS: Record<string, string> = {
  trial: "Trial",
  granted: "Individual",
  checkout: "Waiting for payment",
  scheduled: "Starts later",
  active: "Paid",
  past_due: "Payment failed",
  ended: "Ended",
};

const ACTIONS: Record<string, string> = {
  staff_added: "Added someone to the staff",
  second_factor_reset: "Turned off the second step of an account",
  staff_removed: "Removed someone from the staff",
  organization_suspended: "Suspended an organization",
  organization_restored: "Ended a suspension",
  organization_deleted: "Deleted an organization after its owner decided it",
  plan_given: "Gave an individual plan",
  plan_ended: "Ended an individual plan or trial",
  support_requested: "Asked for support access",
  plan_created: "Created a plan",
  plan_changed: "Changed a plan",
  price_changed: "Changed a price",
  account_disabled: "Disabled an account",
  account_enabled: "Enabled an account",
};

export const PLATFORM_ACTIONS = Object.keys(ACTIONS);
export const describePlatformAction = (action: string) => ACTIONS[action] ?? action;

export function describeState(plan: Schemas["PlanState"]) {
  const until = plan.access_until ? `until ${onDay(plan.access_until)}` : "";
  const seats = plan.seats ? `${plan.seats} seats` : "";
  return [PLAN_STATUS[plan.status], seats, until].filter(Boolean).join(", ");
}
