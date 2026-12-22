"use client";

import { useDeferredValue, useState } from "react";

import type { Employee, Page } from "@/lib/api";
import { useOrgQuery } from "@/lib/use-org";
import { Button } from "./ui/button";
import { TextField } from "./ui/field";

type Props = { label: string; exclude?: string[]; onPick: (employee: Employee) => void };

/** Finds active employees by name, email or code. */
export function EmployeeSearch({ label, exclude = [], onPick }: Props) {
  const [text, setText] = useState("");
  const search = useDeferredValue(text.trim());
  return (
    <div className="grid gap-2">
      <TextField
        label={label}
        type="search"
        placeholder="Search by name, email or code"
        maxLength={100}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {search && (
        <Results
          search={search}
          exclude={exclude}
          onPick={(employee) => {
            setText("");
            onPick(employee);
          }}
        />
      )}
    </div>
  );
}

function Results({ search, exclude, onPick }: Required<Omit<Props, "label">> & { search: string }) {
  const found = useOrgQuery<Page<Employee>>("/employees", { search, page_size: 6 });
  const items = found.data?.items.filter((e) => !exclude.includes(e.id));
  if (found.isError) return <p role="alert">{found.error.message}</p>;
  if (!items) return <p role="status">Searching…</p>;
  if (items.length === 0) return <p className="text-sm text-muted">Nobody matches.</p>;
  return (
    <ul className="grid gap-1">
      {items.map((e) => (
        <li key={e.id}>
          <Button
            size="sm"
            variant="ghost"
            className="w-full justify-start"
            onClick={() => onPick(e)}
          >
            {e.full_name}
          </Button>
        </li>
      ))}
    </ul>
  );
}
