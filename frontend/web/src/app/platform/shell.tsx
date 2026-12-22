"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Building2,
  HeartPulse,
  LayoutDashboard,
  LogOut,
  ScrollText,
  Tags,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { api, ApiError, type Me, type Schemas } from "@/lib/api";
import { SignedIn } from "@/lib/session";
import { cn } from "@/lib/utils";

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
  const pathname = usePathname();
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
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[15.5rem_minmax(0,1fr)]">
      <aside className="flex flex-col gap-5 border-b border-line bg-surface px-4 py-4 lg:sticky lg:top-0 lg:h-dvh lg:border-b-0 lg:border-r lg:py-6">
        <div className="flex items-center justify-between gap-3 lg:grid lg:gap-5">
          <Logo />
          <p className="text-sm font-semibold lg:px-3">Platform administration</p>
        </div>
        <nav
          aria-label="Platform"
          className="-mx-1 flex gap-1 overflow-x-auto px-1 lg:grid lg:gap-0.5"
        >
          {ITEMS.map((item) => {
            const active =
              pathname === item.href ||
              (item.href !== "/platform" && pathname.startsWith(`${item.href}/`));
            return <NavLink key={item.href} {...item} active={active} />;
          })}
          {me.memberships.length > 0 && (
            <NavLink href="/app" label="Your organization" icon={ArrowLeft} active={false} />
          )}
        </nav>
        <div className="flex items-center justify-between gap-2 lg:mt-auto lg:border-t lg:border-line lg:pt-4">
          <p className="min-w-0 truncate text-sm font-medium lg:px-3">{me.user.full_name}</p>
          <Button variant="ghost" size="sm" aria-label="Sign out" onClick={leave}>
            <LogOut />
          </Button>
        </div>
      </aside>
      <main className="mx-auto w-full max-w-6xl px-4 py-8 lg:px-10">{children}</main>
    </div>
  );
}

function NavLink(item: (typeof ITEMS)[number] & { active: boolean }) {
  return (
    <Link
      href={item.href}
      aria-current={item.active ? "page" : undefined}
      className={cn(
        "flex shrink-0 items-center gap-3 rounded-md px-3 py-2 font-medium lg:py-1.5",
        item.active
          ? "bg-brand-soft text-brand-strong"
          : "text-muted hover:bg-canvas hover:text-ink",
      )}
    >
      <item.icon className="size-[1.125rem]" aria-hidden />
      {item.label}
    </Link>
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
