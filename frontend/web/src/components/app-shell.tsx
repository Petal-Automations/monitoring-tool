"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  BriefcaseBusiness,
  Building2,
  CalendarCheck,
  CalendarDays,
  ChartColumn,
  ChartNoAxesGantt,
  CreditCard,
  Eye,
  FileDown,
  IdCard,
  LifeBuoy,
  Images,
  LayoutDashboard,
  LogOut,
  Monitor,
  Network,
  ScrollText,
  ShieldCheck,
  Sparkles,
  UserRound,
  Users,
  Wrench,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";

import { warning } from "@/app/app/billing/status";
import { NEWS_PERMISSIONS, useNews } from "@/lib/use-news";
import { api, type Permission, type Schemas, type SupportAccess } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";
import { Logo } from "./logo";
import { Button } from "./ui/button";
import { controlStyles } from "./ui/field";

type Item = {
  href: string;
  label: string;
  icon: typeof Users;
  permission?: Permission;
  /** Only for people who have an employee record here. */
  ownRecord?: boolean;
};

const ITEMS: Item[] = [
  { href: "/app", label: "Overview", icon: LayoutDashboard },
  { href: "/app/me", label: "My work", icon: BriefcaseBusiness, ownRecord: true },
  { href: "/app/notifications", label: "Notifications", icon: Bell },
  { href: "/app/live", label: "Live", icon: Activity, permission: "activity.read" },
  {
    href: "/app/attendance",
    label: "Attendance",
    icon: CalendarCheck,
    permission: "attendance.read",
  },
  {
    href: "/app/analytics",
    label: "Analytics",
    icon: ChartColumn,
    permission: "attendance.read",
  },
  { href: "/app/activity", label: "Activity", icon: ChartNoAxesGantt, permission: "activity.read" },
  {
    href: "/app/screenshots",
    label: "Screenshots",
    icon: Images,
    permission: "screenshots.read",
  },
  { href: "/app/ai", label: "AI summaries", icon: Sparkles, permission: "ai.use" },
  { href: "/app/reports", label: "Reports", icon: FileDown, permission: "reports.create" },
  { href: "/app/employees", label: "Employees", icon: IdCard, permission: "employees.read" },
  { href: "/app/teams", label: "Teams", icon: Network, permission: "employees.read" },
  { href: "/app/devices", label: "Computers", icon: Monitor, permission: "devices.read" },
  { href: "/app/schedules", label: "Schedules", icon: CalendarDays, permission: "employees.read" },
  { href: "/app/policies", label: "Monitoring", icon: Eye, permission: "policies.read" },
  { href: "/app/members", label: "Access", icon: Users, permission: "members.read" },
  { href: "/app/roles", label: "Roles", icon: ShieldCheck, permission: "roles.read" },
  { href: "/app/audit", label: "Audit log", icon: ScrollText, permission: "audit.read" },
  {
    href: "/app/settings",
    label: "Organization",
    icon: Building2,
    permission: "organization.read",
  },
  { href: "/app/billing", label: "Subscription", icon: CreditCard, permission: "billing.read" },
  {
    href: "/app/support-access",
    label: "Support access",
    icon: LifeBuoy,
    permission: "support.manage",
  },
  { href: "/app/account", label: "Your account", icon: UserRound },
];

function BillingWarning() {
  const orgId = useSession().org.organization_id;
  const subscription = useQuery({
    queryKey: [orgId, "/billing/subscription"],
    queryFn: () => api<Schemas["SubscriptionOut"]>("/billing/subscription", { orgId }),
    staleTime: 300_000,
  });
  const [now] = useState(() => Date.now());
  const text = subscription.data && warning(subscription.data, now);
  if (!text) return null;
  return (
    <p className="mb-6 rounded-md bg-danger-soft px-4 py-3 text-sm text-danger">
      {text}{" "}
      <Link href="/app/billing" className="font-medium underline">
        Open the subscription
      </Link>
    </p>
  );
}

/** Staff of the platform always see whose data is on the screen, and that this is recorded. */
function SupportBanner({ name, until }: { name: string; until: string }) {
  return (
    <p className="mb-6 rounded-md bg-danger-soft px-4 py-3 text-sm text-danger" role="note">
      Support access to {name} until {formatDateTime(until)}. You can only look, and each page that
      you open is written to their audit log.
    </p>
  );
}

function OpenSupportNotice() {
  const open = useOrgQuery<SupportAccess[]>("/support-access").data?.filter(
    (access) => access.status !== "ended",
  );
  if (!open?.length) return null;
  const inside = open.some((access) => access.status === "open");
  return (
    <p className="mb-6 rounded-md bg-brand-soft px-4 py-3 text-sm">
      {inside
        ? "WorkPulse staff can look into your organization at the moment."
        : "WorkPulse staff ask to look into your organization."}{" "}
      <Link href="/app/support-access" className="font-medium underline">
        {inside ? "See or end it" : "Decide"}
      </Link>
    </p>
  );
}

function Unread() {
  const unread = useNews().data?.unread;
  if (!unread) return null;
  return (
    <span className="ml-auto rounded-full bg-brand px-2 text-xs font-semibold leading-5 text-white">
      {unread > 99 ? "99+" : unread}
      <span className="sr-only"> unread</span>
    </span>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, isStaff, org, memberships, can, selectOrg, signOut } = useSession();
  const pathname = usePathname();
  const administers = can("employees.read") || can("members.read");
  const visible = (item: Item) => {
    if (item.ownRecord) return org.employee_id !== null;
    // An overview of the organization has nothing to show an ordinary employee.
    if (item.href === "/app") return administers || org.employee_id === null;
    if (item.href === "/app/notifications") return NEWS_PERMISSIONS.some(can);
    return !item.permission || can(item.permission);
  };
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[15.5rem_minmax(0,1fr)]">
      <aside className="flex flex-col gap-5 border-b border-line bg-surface px-4 py-4 lg:sticky lg:top-0 lg:h-dvh lg:border-b-0 lg:border-r lg:py-6">
        <div className="flex items-center justify-between gap-3 lg:grid lg:justify-stretch lg:gap-5">
          <Logo />
          {memberships.length > 1 ? (
            <select
              aria-label="Organization"
              className={cn(controlStyles, "w-auto min-w-0 lg:w-full")}
              value={org.organization_id}
              onChange={(event) => selectOrg(event.target.value)}
            >
              {memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name}
                </option>
              ))}
            </select>
          ) : (
            <p className="truncate text-sm font-medium text-muted lg:px-3">
              {org.organization_name}
            </p>
          )}
        </div>
        <nav aria-label="Main" className="-mx-1 flex gap-1 overflow-x-auto px-1 lg:grid lg:gap-0.5">
          {ITEMS.filter(visible).map((item) => {
            const active =
              pathname === item.href ||
              (item.href !== "/app" && pathname.startsWith(`${item.href}/`));
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex shrink-0 items-center gap-3 rounded-md px-3 py-2 font-medium lg:py-1.5",
                  active
                    ? "bg-brand-soft text-brand-strong"
                    : "text-muted hover:bg-canvas hover:text-ink",
                )}
              >
                <item.icon className="size-[1.125rem]" aria-hidden />
                {item.label}
                {item.href === "/app/notifications" && <Unread />}
              </Link>
            );
          })}
          {isStaff && (
            <Link
              href="/platform"
              className="flex shrink-0 items-center gap-3 rounded-md px-3 py-2 font-medium text-muted hover:bg-canvas hover:text-ink lg:py-1.5"
            >
              <Wrench className="size-[1.125rem]" aria-hidden />
              Platform
            </Link>
          )}
        </nav>
        <div className="flex items-center justify-between gap-2 lg:mt-auto lg:border-t lg:border-line lg:pt-4">
          <div className="min-w-0 text-sm lg:px-3">
            <p className="truncate font-medium">{user.full_name}</p>
            <p className="truncate text-muted">{org.role_name}</p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            aria-label="Sign out"
            onClick={() => signOut().catch((error: Error) => toast.error(error.message))}
          >
            <LogOut />
          </Button>
        </div>
      </aside>
      {/* A new key drops page state, such as filters, that belongs to the previous organization. */}
      <main key={org.organization_id} className="mx-auto w-full max-w-6xl px-4 py-8 lg:px-10">
        {org.support_until && (
          <SupportBanner name={org.organization_name} until={org.support_until} />
        )}
        {can("support.manage") && pathname !== "/app/support-access" && <OpenSupportNotice />}
        {can("billing.read") && pathname !== "/app/billing" && <BillingWarning />}
        {children}
      </main>
    </div>
  );
}
