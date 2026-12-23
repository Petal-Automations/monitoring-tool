"use client";

import { Check, Monitor, Moon, Sun, SunMoon } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useState } from "react";

import { applyTheme, chosenTheme, type Theme } from "@/lib/theme";
import { cn } from "@/lib/utils";

const CHOICES: { value: Theme | null; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: null, label: "Same as this device", icon: Monitor },
];

export function ThemeMenu({ className }: { className?: string }) {
  const [chosen, setChosen] = useState<Theme | null>(null);
  return (
    <DropdownMenu.Root onOpenChange={(open) => open && setChosen(chosenTheme())}>
      <DropdownMenu.Trigger
        aria-label="Colors"
        className={cn(
          "grid size-10 shrink-0 place-items-center rounded-lg text-muted transition-colors hover:bg-ink/6 hover:text-ink",
          className,
        )}
      >
        <SunMoon className="size-5" aria-hidden />
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={6}
          className="z-50 min-w-52 rounded-xl border border-line bg-surface p-1.5 shadow-float"
        >
          {CHOICES.map(({ value, label, icon: Icon }) => (
            <DropdownMenu.Item
              key={label}
              className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 outline-none data-highlighted:bg-sunken"
              onSelect={() => applyTheme(value)}
            >
              <Icon className="size-4 text-muted" aria-hidden />
              {label}
              {chosen === value && (
                <>
                  <Check className="ml-auto size-4 text-brand" aria-hidden />
                  <span className="sr-only">, chosen</span>
                </>
              )}
            </DropdownMenu.Item>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
