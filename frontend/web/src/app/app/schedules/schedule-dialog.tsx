"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { controlStyles, TextField } from "@/components/ui/field";
import type { Schedule, ScheduleDay } from "@/lib/api";
import { WEEKDAYS } from "@/lib/format";
import { useOrgAction } from "@/lib/use-org";
import { cn } from "@/lib/utils";

type Row = { works: boolean; start_time: string; end_time: string; break_minutes: number };

function toRows(days: ScheduleDay[] | undefined): Row[] {
  return WEEKDAYS.map((_, weekday) => {
    const day = days?.find((d) => d.weekday === weekday);
    return {
      works: days ? day !== undefined : weekday < 5,
      start_time: day?.start_time.slice(0, 5) ?? "09:00",
      end_time: day?.end_time.slice(0, 5) ?? "18:00",
      break_minutes: day?.break_minutes ?? 60,
    };
  });
}

export function ScheduleDialog(props: { schedule: Schedule | null; onClose: () => void }) {
  const { schedule } = props;
  const [name, setName] = useState(schedule?.name ?? "");
  const [grace, setGrace] = useState(schedule?.grace_minutes ?? 10);
  const [rows, setRows] = useState(() => toRows(schedule?.days));
  const save = useOrgAction(props.onClose);

  const set = (index: number, change: Partial<Row>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));

  function submit(event: FormEvent) {
    event.preventDefault();
    const days = rows.flatMap(({ works, ...hours }, weekday) =>
      works ? [{ weekday, ...hours }] : [],
    );
    save.mutate({
      method: schedule ? "PATCH" : "POST",
      path: schedule ? `/schedules/${schedule.id}` : "/schedules",
      body: { name, grace_minutes: grace, days },
      message: schedule ? "Schedule saved" : "Schedule added",
    });
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title={schedule ? `Edit ${schedule.name}` : "Add schedule"}
      description="An end time at or before the start time means that the shift ends the next day."
    >
      <form onSubmit={submit} className="grid gap-5">
        <TextField
          label="Name"
          required
          maxLength={80}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <fieldset className="grid gap-2">
          <legend className="mb-1.5 text-sm font-medium">Working days</legend>
          {rows.map((row, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <label className="flex w-full items-center gap-2 sm:w-28">
                <input
                  type="checkbox"
                  className="size-4 accent-brand"
                  checked={row.works}
                  onChange={(event) => set(i, { works: event.target.checked })}
                />
                {WEEKDAYS[i]}
              </label>
              {row.works ? (
                <>
                  <input
                    type="time"
                    required
                    aria-label={`${WEEKDAYS[i]} start`}
                    className={cn(controlStyles, "w-28 px-2 sm:w-30")}
                    value={row.start_time}
                    onChange={(event) => set(i, { start_time: event.target.value })}
                  />
                  <input
                    type="time"
                    required
                    aria-label={`${WEEKDAYS[i]} end`}
                    className={cn(controlStyles, "w-28 px-2 sm:w-30")}
                    value={row.end_time}
                    onChange={(event) => set(i, { end_time: event.target.value })}
                  />
                  <input
                    type="number"
                    required
                    min={0}
                    max={240}
                    aria-label={`${WEEKDAYS[i]} break in minutes`}
                    className={cn(controlStyles, "w-14 px-2 sm:w-16")}
                    value={row.break_minutes}
                    onChange={(event) => set(i, { break_minutes: event.target.valueAsNumber })}
                  />
                </>
              ) : (
                <span className="flex h-10 items-center text-muted">Day off</span>
              )}
            </div>
          ))}
          <p className="text-sm text-muted">Start, end, and break in minutes.</p>
        </fieldset>
        <TextField
          label="Minutes before an arrival counts as late"
          type="number"
          required
          min={0}
          max={120}
          value={grace}
          onChange={(event) => setGrace(event.target.valueAsNumber)}
        />
        <Button
          type="submit"
          className="justify-self-start"
          disabled={save.isPending || !rows.some((row) => row.works)}
        >
          {schedule ? "Save schedule" : "Add schedule"}
        </Button>
      </form>
    </Dialog>
  );
}
