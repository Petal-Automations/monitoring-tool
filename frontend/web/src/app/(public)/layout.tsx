import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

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
      <header className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-8 gap-y-3 px-5 py-5">
        <Link href="/" aria-label="WorkPulse AI, start page" className="rounded">
          <Logo />
        </Link>
        <nav
          aria-label="Pages"
          className="order-last flex w-full flex-wrap gap-x-5 gap-y-2 lg:order-none lg:w-auto lg:flex-1"
        >
          {PAGES.map(([href, label]) => (
            <Link key={href} href={href} className="rounded py-1 text-muted hover:text-ink">
              {label}
            </Link>
          ))}
        </nav>
        <Button asChild variant="ghost" className="ml-auto">
          <Link href="/login">Sign in</Link>
        </Button>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="mx-auto w-full max-w-6xl px-5 py-8 text-sm text-muted">
        WorkPulse AI is in development. Your organization decides whether and how monitoring is
        lawful where it operates.
      </footer>
    </div>
  );
}
