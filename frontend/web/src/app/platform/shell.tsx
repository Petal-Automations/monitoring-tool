"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Building2,
  HeartPulse,
  LayoutDashboard,
  ScrollText,
  Tags,
  Users,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { SideShell } from "@/components/side-shell";
import { Button } from "@/components/ui/button";
import { api, ApiError, type Me, type Schemas } from "@/lib/api";
import { SignedIn } from "@/lib/session";

const ITEMS = [
  { href: "/platform", label: "Overview", icon: LayoutDashboard },
  { href: "/platform/organizations", label: "Organizations", icon: Building2 },
  { href: "/platform/plans", label: "Plans and prices", icon: Tags },
  { href: "/platform/users", label: "Accounts", icon: Users },
  { href: "/platform/health", label: "System health", icon: HeartPulse },
  { href: "/platform/history", label: "History", icon: ScrollText },
];

export function PlatformShell({ children }: { children: ReactNode }) {
  return (
    <SignedIn>
      {({ me, signOut }) => (
        <Shell me={me} signOut={signOut}>
          {children}
        </Shell>
      )}
    </SignedIn>
  );
}

type Props = { me: Me; signOut: () => Promise<void>; children: ReactNode };

function Shell({ me, signOut, children }: Props) {
  // The server decides. This only finds out whether the session is still fresh enough.
  const entry = useQuery({
    queryKey: ["platform", "/overview", undefined],
    queryFn: () => api<Schemas["Overview"]>("/admin/overview"),
    enabled: me.is_platform_admin && me.second_factor,
    retry: false,
  });
  const leave = () => signOut().catch((error: Error) => toast.error(error.message));

  if (!me.is_platform_admin) {
    return (
      <Message title="This page does not exist">
        <Button asChild className="mt-4">
          <Link href="/app">Go to your organization</Link>
        </Button>
      </Message>
    );
  }
  if (entry.error instanceof ApiError && entry.error.code === "sign_in_again") {
    return (
      <Message title="Please sign in again">
        <p className="mt-2 text-muted">This area asks for your password every 12 hours.</p>
        <Button className="mt-4" onClick={leave}>
          Sign out
        </Button>
      </Message>
    );
  }
  if (!me.second_factor) {
    return (
      <Message title="Turn on the second step for sign-in">
        <p className="mt-2 text-muted">
          This area reaches every organization, so a password alone does not open it. You need an
          authenticator app on your phone.
        </p>
        <Button asChild className="mt-4">
          <Link href="/app/account">Go to your account</Link>
        </Button>
      </Message>
    );
  }
  const groups = [{ items: ITEMS }];
  if (me.memberships.length > 0) {
    groups.push({ items: [{ href: "/app", label: "Your organization", icon: ArrowLeft }] });
  }
  return (
    <SideShell
      label="Platform"
      root="/platform"
      groups={groups}
      person={{ name: me.user.full_name }}
      onSignOut={leave}
      place={
        <p className="rounded-lg bg-deep-raised px-3 py-2 text-sm font-medium">
          Platform administration
        </p>
      }
    >
      <main className="mx-auto w-full max-w-[84rem] px-4 pb-16 pt-7 lg:px-8">{children}</main>
    </SideShell>
  );
}

function Message({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto mt-24 max-w-md px-4">
      <h1 className="text-xl font-semibold">{title}</h1>
      {children}
    </main>
  );
}
