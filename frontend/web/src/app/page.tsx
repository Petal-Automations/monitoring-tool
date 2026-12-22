import Link from "next/link";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

const COMMITMENTS = [
  ["Always visible", "The desktop app shows when monitoring is on. It has no hidden mode."],
  ["Working hours only", "Monitoring follows the schedule in your policy and stops for breaks."],
  [
    "No keystrokes, camera or microphone",
    "WorkPulse never records what people type, say or look like.",
  ],
  ["Access leaves a trace", "Changes by administrators go to an audit log that nobody can edit."],
];

export default function LandingPage() {
  return (
    <>
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5">
        <Logo />
        <nav className="flex gap-2">
          <Button asChild variant="ghost">
            <Link href="/pricing">Pricing</Link>
          </Button>
          <Button asChild variant="ghost">
            <Link href="/login">Sign in</Link>
          </Button>
        </nav>
      </header>
      <main>
        <section className="mx-auto max-w-6xl px-5 pb-20 pt-16 sm:pt-24">
          <h1 className="max-w-3xl text-4xl font-semibold leading-tight tracking-tight sm:text-6xl sm:leading-[1.05]">
            Workforce monitoring your team can see
          </h1>
          <p className="mt-6 max-w-xl text-lg text-muted">
            Understand attendance and working time with rules that everyone in the company can read.
          </p>
          <Button asChild size="lg" className="mt-9">
            <Link href="/register">Create your organization</Link>
          </Button>
        </section>
        <section className="bg-brand-strong text-white">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 className="text-2xl font-semibold tracking-tight">What we commit to</h2>
            <dl className="mt-8 grid gap-x-14 gap-y-9 sm:grid-cols-2">
              {COMMITMENTS.map(([title, text]) => (
                <div key={title}>
                  <dt className="text-lg font-medium">{title}</dt>
                  <dd className="mt-1 max-w-md text-white/80">{text}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>
      </main>
      <footer className="mx-auto max-w-6xl px-5 py-8 text-sm text-muted">
        WorkPulse AI is in development. Your organization decides whether and how monitoring is
        lawful where it operates.
      </footer>
    </>
  );
}
