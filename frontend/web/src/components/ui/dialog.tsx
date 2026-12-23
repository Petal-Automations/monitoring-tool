"use client";

import { X } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  children: ReactNode;
  wide?: boolean;
};

export function Dialog({ open, onOpenChange, title, description, children, wide }: Props) {
  return (
    <Primitive.Root open={open} onOpenChange={onOpenChange}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-40 bg-[#061a20]/55 backdrop-blur-[2px]" />
        <Primitive.Content
          className={cn(
            "fixed left-1/2 top-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl border border-line bg-surface p-6 shadow-float",
            wide ? "max-w-5xl" : "max-w-lg",
          )}
        >
          <Primitive.Title className="pr-8 text-xl font-semibold tracking-tight">
            {title}
          </Primitive.Title>
          <Primitive.Description className="mt-1 text-sm text-muted">
            {description}
          </Primitive.Description>
          <div className="mt-5">{children}</div>
          <Primitive.Close
            aria-label="Close"
            className="absolute right-4 top-4 rounded-lg p-1.5 text-muted transition-colors hover:bg-ink/6 hover:text-ink"
          >
            <X className="size-5" />
          </Primitive.Close>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
