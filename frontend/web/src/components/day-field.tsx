"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";

import type { Department, Team } from "@/lib/api";
import { addDays } from "@/lib/time";
import { useSession } from "@/lib/session";
import { useOrgQuery } from "@/lib/use-org";
import { Button } from "./ui/button";
import { SelectField, TextField } from "./ui/field";

type Props = { label: string; value: string; onChange: (value: string) => void };

/** A date with buttons for the day before and after. */
export function DayField({ label, value, onChange }: Props) {
  return (
    <div className="flex items-end gap-1">
      <div className="grow">
        <TextField
          label={label}
          type="date"
          value={value}
          // The field is empty while someone types a new date.
          onChange={(event) => event.target.value && onChange(event.target.value)}
        />
      </div>
      <Button
        variant="ghost"
        className="px-2.5"
        aria-label="Day before"
        onClick={() => onChange(addDays(value, -1))}
      >
        <ChevronLeft aria-hidden />
      </Button>
      <Button
        variant="ghost"
        className="px-2.5"
        aria-label="Day after"
        onClick={() => onChange(addDays(value, 1))}
      >
        <ChevronRight aria-hidden />
      </Button>
    </div>
  );
}

export function TeamField({ value, onChange }: Omit<Props, "label">) {
  return useSession().can("employees.read") ? <Teams value={value} onChange={onChange} /> : null;
}

function Teams({ value, onChange }: Omit<Props, "label">) {
  const teams = useOrgQuery<Team[]>("/teams");
  return (
    <SelectField label="Team" value={value} onChange={(event) => onChange(event.target.value)}>
      <option value="">Everyone</option>
      {teams.data?.map((t) => (
        <option key={t.id} value={t.id}>
          {t.name}
        </option>
      ))}
    </SelectField>
  );
}

export function DepartmentField({ value, onChange }: Omit<Props, "label">) {
  return useSession().can("employees.read") ? (
    <Departments value={value} onChange={onChange} />
  ) : null;
}

function Departments({ value, onChange }: Omit<Props, "label">) {
  const departments = useOrgQuery<Department[]>("/departments");
  return (
    <SelectField
      label="Department"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">All departments</option>
      {departments.data?.map((d) => (
        <option key={d.id} value={d.id}>
          {d.name}
        </option>
      ))}
    </SelectField>
  );
}
