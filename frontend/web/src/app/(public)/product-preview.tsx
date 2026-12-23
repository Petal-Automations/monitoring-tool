import { Avatar } from "@/components/avatar";
import { STATES, StateDot } from "@/components/live";
import { ProportionBar } from "@/components/proportions";
import type { LivePerson } from "@/lib/api";

type State = LivePerson["state"];

const COUNTS: [State, number, string][] = [
  ["active", 31, "bg-mark-active"],
  ["break", 6, "bg-mark-break"],
  ["idle", 4, "bg-mark-idle"],
  ["offline", 3, "bg-ink/10"],
];
const PEOPLE: [string, string, State][] = [
  ["Meera Iyer", "Figma", "active"],
  ["Arjun Nair", "Visual Studio Code", "active"],
  ["Fatima Sheikh", "Lunch", "break"],
  ["Joseph Mathew", "helpdesk.example", "active"],
];
/** Active, idle and break time of a day, in tenths of an hour. */
const DAYS: [string, number, number, number][] = [
  ["Mon", 71, 9, 8],
  ["Tue", 68, 12, 9],
  ["Wed", 74, 8, 8],
  ["Thu", 66, 14, 9],
  ["Fri", 62, 10, 10],
];

/** The overview with invented people, drawn with the parts of the real one. */
export function ProductPreview() {
  return (
    <figure>
      <div
        role="img"
        aria-label="The overview of an example company: 31 people are active, 6 on a break, 4 idle and 3 not connected."
        className="overflow-hidden rounded-2xl border border-line bg-canvas text-ink shadow-float"
      >
        <div aria-hidden className="grid gap-4 p-4 sm:p-6 md:grid-cols-5">
          <div className="rounded-xl border border-line bg-surface p-5 md:col-span-3">
            <p className="text-lg font-semibold tracking-tight">Now</p>
            <ProportionBar
              className="mt-4"
              parts={COUNTS.map(([state, count, color]) => ({
                label: STATES[state].label,
                count,
                color,
              }))}
            />
            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {COUNTS.map(([state, count]) => (
                <div key={state}>
                  <p className="text-3xl font-semibold tracking-tight tabular-nums">{count}</p>
                  <p className="flex items-center gap-2 text-sm text-muted">
                    <StateDot state={state} />
                    {STATES[state].label}
                  </p>
                </div>
              ))}
            </div>
            <div className="mt-5 grid gap-x-8 border-t border-line pt-3 sm:grid-cols-2">
              {PEOPLE.map(([name, doing, state]) => (
                <div key={name} className="flex min-w-0 items-center gap-3 py-2">
                  <Avatar name={name} size="sm" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{name}</p>
                    <p className="truncate text-sm text-muted">{doing}</p>
                  </div>
                  <StateDot state={state} />
                </div>
              ))}
            </div>
          </div>
          <div className="flex flex-col rounded-xl border border-line bg-surface p-5 md:col-span-2">
            <p className="text-lg font-semibold tracking-tight">Average working day</p>
            <div className="mt-5 flex min-h-44 flex-1 items-stretch justify-between gap-3">
              {DAYS.map(([day, active, idle, pause]) => (
                <div key={day} className="flex flex-1 flex-col items-center gap-2">
                  <div className="flex w-full max-w-9 flex-1 flex-col justify-end gap-0.5">
                    <span className="rounded-t bg-mark-break" style={{ height: `${pause}%` }} />
                    <span className="bg-mark-idle" style={{ height: `${idle}%` }} />
                    <span className="bg-mark-active" style={{ height: `${active}%` }} />
                  </div>
                  <span className="text-sm text-muted">{day}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
      <figcaption className="mt-3 text-center text-sm text-muted">
        Example with invented people
      </figcaption>
    </figure>
  );
}
