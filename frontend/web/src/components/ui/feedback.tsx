import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function Notice({ tone, children }: { tone: "danger" | "good"; children: ReactNode }) {
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn(
        "rounded-md px-4 py-3 text-sm",
        tone === "danger" ? "bg-danger-soft text-danger" : "bg-good-soft text-good",
      )}
    >
      {children}
    </div>
  );
}

export function Badge({
  children,
  tone = "plain",
}: {
  children: ReactNode;
  tone?: "plain" | "brand";
}) {
  return (
    <span
      className={cn(
        "inline-block whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium",
        tone === "brand" ? "bg-brand-soft text-brand-strong" : "bg-canvas text-muted",
      )}
    >
      {children}
    </span>
  );
}
