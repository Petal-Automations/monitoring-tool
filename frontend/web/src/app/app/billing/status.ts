import type { Schemas } from "@/lib/api";

type Subscription = Schemas["SubscriptionOut"];

export function onDay(iso: string | null) {
  if (!iso) return "";
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "long" }).format(new Date(iso));
}

export function statusText(found: Subscription) {
  switch (found.status) {
    case "unlimited":
      return "Billing is not set up on this server, so nothing is limited.";
    case "trial":
      return `Trial until ${onDay(found.access_until)}. After that, nothing new is recorded until you choose a plan.`;
    case "past_due":
      return `The last payment failed, and the payment provider will try again. Without a payment, recording stops on ${onDay(found.grace_until)}.`;
    case "granted":
      return `Individual plan until ${onDay(found.access_until)}. After that, nothing new is recorded until you choose a plan or WorkPulse extends it.`;
    case "ended":
      return "No active subscription. Nothing new is recorded. Everything that exists stays readable until its retention time is over.";
    default:
      return found.cancel_at_end
        ? `Paid until ${onDay(found.access_until)}. It is not renewed after that.`
        : `Paid until ${onDay(found.access_until)}, then renewed.`;
  }
}

/** A line for the top of every page, only when someone has to do something. */
export function warning(found: Subscription, now: number) {
  if (found.next?.status === "scheduled") return null;
  if (found.status === "ended") {
    return "Your organization has no active subscription, so nothing new is recorded.";
  }
  if (found.status === "past_due") {
    return `Your last payment failed. Without a payment, recording stops on ${onDay(found.grace_until)}.`;
  }
  if (!found.access_until) return null;
  const days = (new Date(found.access_until).getTime() - now) / 86_400_000;
  if (days > 5) return null;
  if (found.status === "trial") return `Your trial ends on ${onDay(found.access_until)}.`;
  if (found.status === "granted") return `Your plan ends on ${onDay(found.access_until)}.`;
  return found.cancel_at_end ? `Your subscription ends on ${onDay(found.access_until)}.` : null;
}
