import { Eye, Clock, KeyboardOff, ScrollText } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { ThemeMenu } from "@/components/theme-menu";

const COMMITMENTS = [
  [Eye, "Always visible", "The desktop app shows when monitoring is on. It has no hidden mode."],
  [
    Clock,
    "Working hours only",
    "Monitoring follows the schedule in the policy and stops for breaks.",
  ],
  [
    KeyboardOff,
    "No keystrokes, camera or microphone",
    "WorkPulse never records what people type, say or look like.",
  ],
  [
    ScrollText,
    "Access leaves a trace",
    "Changes by administrators go to an audit log that nobody can edit.",
  ],
] as const;

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-2">
      <div className="flex min-h-dvh flex-col px-5 py-6 sm:px-10">
        <div className="flex items-center justify-between">
          <Link href="/" className="rounded">
            <Logo />
          </Link>
          <ThemeMenu />
        </div>
        <main className="mx-auto my-auto w-full max-w-md py-10 [&_form>button[type=submit]]:h-11 [&_form>button[type=submit]]:w-full">
          {children}
        </main>
      </div>
      <aside
        aria-label="What we commit to"
        className="hidden bg-deep px-14 text-white lg:grid lg:content-center"
      >
        <div className="max-w-lg">
          <p className="text-balance text-4xl font-semibold leading-tight tracking-tight">
            Workforce monitoring your team can see
          </p>
          <dl className="mt-12 grid gap-8">
            {COMMITMENTS.map(([Icon, title, text]) => (
              <div key={title} className="grid grid-cols-[auto_1fr] gap-x-5">
                <Icon
                  className="row-span-2 mt-0.5 size-6 text-deep-accent"
                  strokeWidth={1.75}
                  aria-hidden
                />
                <dt className="text-lg font-medium">{title}</dt>
                <dd className="col-start-2 mt-0.5 text-deep-muted">{text}</dd>
              </div>
            ))}
          </dl>
        </div>
      </aside>
    </div>
  );
}
