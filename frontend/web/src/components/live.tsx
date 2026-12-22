import type { Live, LivePerson } from "@/lib/api";
import { cn } from "@/lib/utils";

type State = LivePerson["state"];

// Each state has its own shape, so that nobody depends on the color.
export const STATES: Record<State, { label: string; dot: string }> = {
  active: { label: "Active", dot: "bg-brand" },
  break: { label: "On a break", dot: "bg-[#b87a10] rounded-none" },
  idle: { label: "Idle", dot: "border-2 border-[#5f767c]" },
  connected: { label: "Not recorded now", dot: "border-2 border-line" },
  offline: { label: "Not connected", dot: "bg-line h-0.5 rounded-none" },
};

export const STATE_ORDER = Object.keys(STATES) as State[];

export function stateCount(counts: Live["counts"], state: State) {
  return counts[state === "break" ? "on_break" : state];
}

export function StateDot({ state }: { state: State }) {
  return (
    <span
      aria-hidden
      className={cn("inline-block size-2.5 shrink-0 rounded-full", STATES[state].dot)}
    />
  );
}

/** The program and website in front, if they are recorded. */
export function InFront({ person }: { person: LivePerson }) {
  if (!person.program && !person.website) return null;
  return (
    <span className="block min-w-44 [overflow-wrap:anywhere]">
      {person.program}
      {person.website && (
        <>
          {person.program && " "}
          <span className="text-muted">{person.website}</span>
        </>
      )}
    </span>
  );
}
