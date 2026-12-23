import { Check, Inbox } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

export function PageHeader({
  title,
  description,
  action,
  picture,
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  /** Stands before the title, such as the initials of a person. */
  picture?: ReactNode;
}) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
      <div className="flex min-w-0 items-center gap-4">
        {picture}
        <div className="min-w-0">
          <h1 className="text-[1.75rem] font-semibold leading-tight tracking-tight [overflow-wrap:anywhere]">
            {title}
          </h1>
          {description && <p className="mt-1.5 max-w-3xl text-muted">{description}</p>}
        </div>
      </div>
      {action}
    </header>
  );
}

export function Panel({ className, ...props }: ComponentProps<"section">) {
  return (
    <section
      className={cn("rounded-xl border border-line bg-surface shadow-card", className)}
      {...props}
    />
  );
}

/** The styles of a table head, shared by the tables that are not a `DataTable`. */
export const tableHead = "border-b border-line bg-sunken text-sm text-muted";

/** What a list says when there is nothing in it. */
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto grid max-w-md justify-items-center gap-3 px-5 py-12 text-center text-muted">
      <Inbox className="size-8 opacity-50" strokeWidth={1.5} aria-hidden />
      <div>{children}</div>
    </div>
  );
}

/** Lines that an employee is told about, in two columns where there is room. */
export function CheckedList({ lines, className }: { lines: string[]; className?: string }) {
  return (
    <ul className={cn("grid gap-x-10 gap-y-2.5 lg:grid-cols-2", className)}>
      {lines.map((line) => (
        <li key={line} className="flex gap-2.5">
          <Check className="mt-1 size-4 shrink-0 text-brand" aria-hidden />
          <span>{line}</span>
        </li>
      ))}
    </ul>
  );
}
