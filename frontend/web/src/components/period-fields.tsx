"use client";

import { useState } from "react";

import { daysOf, PERIODS, type Days, type PeriodName } from "@/lib/period";
import { today } from "@/lib/time";
import { SelectField, TextField } from "./ui/field";

/** A named period, or two dates. */
export function PeriodFields({
  initial,
  days,
  onChange,
}: {
  initial: PeriodName;
  days: Days;
  onChange: (days: Days) => void;
}) {
  const [name, setName] = useState<PeriodName>(initial);
  const [typed, setTyped] = useState(days);
  const type = (change: Partial<Days>) => {
    const next = { ...typed, ...change };
    setTyped(next);
    // A field is empty while someone types, and the days can be in the wrong order for a moment.
    if (next.first_day && next.last_day && next.first_day <= next.last_day) onChange(next);
  };
  return (
    <>
      <SelectField
        label="Period"
        value={name}
        onChange={(event) => {
          const chosen = event.target.value as PeriodName;
          setName(chosen);
          if (chosen === "custom") return setTyped(days);
          onChange(daysOf(chosen, today()));
        }}
      >
        {Object.entries(PERIODS).map(([key, label]) => (
          <option key={key} value={key}>
            {label}
          </option>
        ))}
      </SelectField>
      {name === "custom" && (
        <>
          <TextField
            label="First day"
            type="date"
            value={typed.first_day}
            onChange={(event) => type({ first_day: event.target.value })}
          />
          <TextField
            label="Last day"
            type="date"
            value={typed.last_day}
            error={
              typed.first_day > typed.last_day
                ? "The last day must not be before the first"
                : undefined
            }
            onChange={(event) => type({ last_day: event.target.value })}
          />
        </>
      )}
    </>
  );
}
