import type { Metadata } from "next";
import Link from "next/link";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { PriceList } from "./price-list";

export const metadata: Metadata = {
  title: "Pricing",
  description: "What WorkPulse AI costs for each employee.",
};

export default function PricingPage() {
  return (
    <>
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5">
        <Link href="/" aria-label="WorkPulse AI, start page">
          <Logo />
        </Link>
        <nav className="flex gap-2">
          <Button asChild variant="ghost">
            <Link href="/login">Sign in</Link>
          </Button>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-5 pb-20 pt-10">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Pricing</h1>
        <p className="mb-8 mt-3 max-w-prose text-lg text-muted">
          You pay for each active employee. A new organization can try everything first, without a
          payment.
        </p>
        <PriceList />
      </main>
    </>
  );
}
