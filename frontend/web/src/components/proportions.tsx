import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export type Proportion = { label: string; count: number; color: string; mark?: ReactNode };

/** One bar that shows how a group of people divides. The numbers are in the list that goes with it. */
export function ProportionBar({ parts, className }: { parts: Proportion[]; className?: string }) {
  const filled = parts.filter((part) => part.count > 0);
  return (
    <div
      aria-hidden
      className={cn("flex h-3 gap-0.5 overflow-hidden rounded-full bg-ink/6", className)}
    >
      {filled.map((part) => (
        <span
          key={part.label}
          title={`${part.label}: ${part.count}`}
          className={part.color}
          style={{ flexGrow: part.count }}
        />
      ))}
    </div>
  );
}
