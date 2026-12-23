import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { ThemeMenu } from "@/components/theme-menu";

const PAGES = [
  ["/features", "Features"],
  ["/how-it-works", "How it works"],
  ["/security", "Security and privacy"],
  ["/pricing", "Pricing"],
  ["/contact", "Contact"],
] as const;

export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="bg-deep text-white [&_:focus-visible]:outline-deep-accent">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-9 gap-y-3 px-5 py-5">
          <Link href="/" aria-label="WorkPulse AI, start page" className="rounded">
            <Logo onDeep />
          </Link>
          <nav
            aria-label="Pages"
            className="order-last flex w-full flex-wrap gap-x-6 gap-y-1 lg:order-none lg:w-auto lg:flex-1"
          >
            {PAGES.map(([href, label]) => (
              <Link
                key={href}
                href={href}
                className="rounded py-1 text-deep-muted transition-colors hover:text-white"
              >
                {label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <ThemeMenu className="text-deep-muted hover:bg-white/10 hover:text-white" />
            <Link
              href="/login"
              className="rounded-lg border border-deep-line px-4 py-2 font-medium transition-colors hover:bg-white/10"
            >
              Sign in
            </Link>
          </div>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="border-t border-line">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-x-10 gap-y-4 px-5 py-8 text-sm text-muted">
          <Logo />
          <p className="max-w-lg">
            WorkPulse AI is in development. Your organization decides whether and how monitoring is
            lawful where it operates.
          </p>
        </div>
      </footer>
    </div>
  );
}
