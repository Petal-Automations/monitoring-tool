import { Activity, CalendarCheck, Check, ChartColumn, X } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { ProductPreview } from "./product-preview";

const ANSWERS = [
  {
    icon: CalendarCheck,
    title: "Who is in today?",
    text: "Start, end, breaks, late arrivals and overtime, worked out from the schedule of each team.",
  },
  {
    icon: Activity,
    title: "What is going on now?",
    text: "Who is working, on a break or away. States only, never a live picture of a screen.",
  },
  {
    icon: ChartColumn,
    title: "Where does the time go?",
    text: "Programs and websites by category, and you decide what each category means.",
  },
];

const RECORDED = [
  "Active, idle and break time",
  "The name of the program in front, if your policy says so",
  "The domain of a website, if your policy says so",
  "Screenshots only after you turn them on, and people see who opened them",
];
const NEVER = [
  "Keystrokes, passwords and the contents of forms",
  "The camera and the microphone",
  "Full website addresses",
  "What people do during their breaks",
];

export default function LandingPage() {
  return (
    <>
      <section className="relative overflow-hidden bg-deep text-white">
        <div className="mx-auto max-w-6xl px-5 pb-56 pt-14 text-center sm:pt-20">
          <h1 className="mx-auto max-w-4xl text-[2.625rem] font-semibold leading-[1.05] tracking-tight sm:text-7xl">
            Workforce monitoring your team can see
          </h1>
          <p className="mx-auto mt-6 max-w-xl text-lg text-deep-muted sm:text-xl">
            Understand attendance and working time with rules that everyone in the company can read.
          </p>
          <div className="mt-9 flex flex-wrap items-center justify-center gap-3">
            <Button
              asChild
              size="lg"
              className="bg-deep-accent text-deep hover:bg-white focus-visible:outline-white"
            >
              <Link href="/register">Create your organization</Link>
            </Button>
            <Link
              href="/how-it-works"
              className="inline-flex h-12 items-center rounded-lg border border-deep-line px-6 text-base font-medium transition-colors hover:bg-white/10 focus-visible:outline-deep-accent"
            >
              See how it works
            </Link>
          </div>
        </div>
      </section>
      <div className="relative mx-auto -mt-44 max-w-6xl px-5">
        <ProductPreview />
      </div>

      <section className="mx-auto max-w-6xl px-5 py-20">
        <h2 className="max-w-2xl text-3xl font-semibold tracking-tight sm:text-4xl">
          Clear answers, without asking around
        </h2>
        <dl className="mt-10 grid gap-10 md:grid-cols-3">
          {ANSWERS.map(({ icon: Icon, title, text }) => (
            <div key={title}>
              <dt>
                <Icon className="size-7 text-brand" strokeWidth={1.75} aria-hidden />
                <span className="mt-4 block text-xl font-semibold tracking-tight">{title}</span>
              </dt>
              <dd className="mt-2 text-muted">{text}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="border-y border-line bg-surface">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <h2 className="max-w-2xl text-3xl font-semibold tracking-tight sm:text-4xl">
            The line is the same for everyone
          </h2>
          <p className="mt-4 max-w-prose text-lg text-muted">
            Employees read the list before anything starts, and see the same records as their
            managers.
          </p>
          <div className="mt-10 grid gap-x-14 gap-y-10 md:grid-cols-2">
            <Lines title="What can be recorded" lines={RECORDED} />
            <Lines title="What is never recorded" lines={NEVER} never />
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 py-20">
        <div className="flex flex-wrap items-center justify-between gap-8 rounded-2xl bg-deep px-7 py-10 text-white sm:px-12">
          <div>
            <h2 className="text-3xl font-semibold tracking-tight">Try it with a small team</h2>
            <p className="mt-2 max-w-md text-deep-muted">
              A new organization starts with every kind of recording off. You switch on what you
              need.
            </p>
          </div>
          <Link
            href="/pricing"
            className="inline-flex h-12 items-center rounded-lg bg-deep-accent px-6 text-base font-medium text-deep transition-colors hover:bg-white focus-visible:outline-white"
          >
            Compare the plans
          </Link>
        </div>
      </section>
    </>
  );
}

function Lines({ title, lines, never }: { title: string; lines: string[]; never?: boolean }) {
  const Icon = never ? X : Check;
  return (
    <div>
      <h3 className="text-xl font-semibold tracking-tight">{title}</h3>
      <ul className="mt-4 divide-y divide-line border-t border-line">
        {lines.map((line) => (
          <li key={line} className="flex gap-3 py-3.5">
            <span
              className={
                never
                  ? "grid size-6 shrink-0 place-items-center rounded-full bg-danger-soft text-danger"
                  : "grid size-6 shrink-0 place-items-center rounded-full bg-good-soft text-good"
              }
            >
              <Icon className="size-3.5" strokeWidth={2.5} aria-hidden />
            </span>
            {line}
          </li>
        ))}
      </ul>
    </div>
  );
}
