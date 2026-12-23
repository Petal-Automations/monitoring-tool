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
import { SideShell, type NavItem } from "./side-shell";

type Item = NavItem & {
  permission?: Permission;
  /** Only for people who have an employee record here. */
  ownRecord?: boolean;
};

const GROUPS: { title?: string; items: Item[] }[] = [
  {
    items: [
      { href: "/app", label: "Overview", icon: LayoutDashboard },
      { href: "/app/me", label: "My work", icon: BriefcaseBusiness, ownRecord: true },
    ],
  },
  {
    title: "Work",
    items: [
      { href: "/app/live", label: "Live", icon: Activity, permission: "activity.read" },
      {
        href: "/app/attendance",
        label: "Attendance",
        icon: CalendarCheck,
        permission: "attendance.read",
      },
      {
        href: "/app/activity",
        label: "Activity",
        icon: ChartNoAxesGantt,
        permission: "activity.read",
      },
      {
        href: "/app/screenshots",
        label: "Screenshots",
        icon: Images,
        permission: "screenshots.read",
      },
    ],
  },
  {
    title: "Insights",
    items: [
      {
        href: "/app/analytics",
        label: "Analytics",
        icon: ChartColumn,
        permission: "attendance.read",
      },
      { href: "/app/ai", label: "AI summaries", icon: Sparkles, permission: "ai.use" },
      { href: "/app/reports", label: "Reports", icon: FileDown, permission: "reports.create" },
    ],
  },
  {
    title: "People and computers",
    items: [
      { href: "/app/employees", label: "Employees", icon: IdCard, permission: "employees.read" },
      { href: "/app/teams", label: "Teams", icon: Network, permission: "employees.read" },
      { href: "/app/devices", label: "Computers", icon: Monitor, permission: "devices.read" },
      {
        href: "/app/schedules",
        label: "Schedules",
        icon: CalendarDays,
        permission: "employees.read",
      },
      { href: "/app/policies", label: "Monitoring", icon: Eye, permission: "policies.read" },
    ],
  },
  {
    title: "Administration",
    items: [
      { href: "/app/members", label: "Access", icon: Users, permission: "members.read" },
      { href: "/app/roles", label: "Roles", icon: ShieldCheck, permission: "roles.read" },
      { href: "/app/audit", label: "Audit log", icon: ScrollText, permission: "audit.read" },
      {
        href: "/app/settings",
        label: "Organization",
        icon: Building2,
        permission: "organization.read",
      },
      {
        href: "/app/billing",
        label: "Subscription",
        icon: CreditCard,
        permission: "billing.read",
      },
      {
        href: "/app/support-access",
        label: "Support access",
        icon: LifeBuoy,
        permission: "support.manage",
      },
      { href: "/app/account", label: "Your account", icon: UserRound },
    ],
  },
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
    <p className="mb-6 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger">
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
    <p className="mb-6 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger" role="note">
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
    <p className="mb-6 rounded-xl bg-brand-soft px-4 py-3 text-sm">
      {inside
        ? "WorkPulse staff can look into your organization at the moment."
        : "WorkPulse staff ask to look into your organization."}{" "}
      <Link href="/app/support-access" className="font-medium underline">
        {inside ? "See or end it" : "Decide"}
      </Link>
    </p>
  );
}

function NewsLink({ current }: { current: boolean }) {
  const unread = useNews().data?.unread;
  return (
    <Link
      href="/app/notifications"
      title="Notifications"
      aria-current={current ? "page" : undefined}
      className={cn(
        "relative grid size-10 shrink-0 place-items-center rounded-lg transition-colors hover:bg-ink/6 hover:text-ink",
        current ? "bg-ink/6 text-ink" : "text-muted",
      )}
    >
      <Bell className="size-5" aria-hidden />
      <span className="sr-only">Notifications</span>
      {!!unread && (
        <span className="absolute right-0.5 top-0.5 min-w-[1.125rem] rounded-full bg-brand px-1 text-center text-[0.6875rem] font-semibold leading-[1.125rem] text-on-brand">
          {unread > 99 ? "99+" : unread}
          <span className="sr-only"> unread</span>
        </span>
      )}
    </Link>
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
    return !item.permission || can(item.permission);
  };
  const groups = GROUPS.map((group) => ({ ...group, items: group.items.filter(visible) })).filter(
    (group) => group.items.length > 0,
  );
  if (isStaff) {
    groups.push({
      title: "WorkPulse staff",
      items: [{ href: "/platform", label: "Platform", icon: Wrench }],
    });
  }
  return (
    <SideShell
      label="Main"
      root="/app"
      groups={groups}
      person={{ name: user.full_name, detail: org.role_name }}
      onSignOut={() => signOut().catch((error: Error) => toast.error(error.message))}
      tools={NEWS_PERMISSIONS.some(can) && <NewsLink current={pathname === "/app/notifications"} />}
      place={
        memberships.length > 1 ? (
          <select
            aria-label="Organization"
            className="h-10 w-full rounded-lg border border-deep-line bg-deep-raised px-3 text-white [--color-muted:var(--color-deep-muted)] [color-scheme:dark]"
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
          <p className="truncate rounded-lg bg-deep-raised px-3 py-2 text-sm font-medium">
            {org.organization_name}
          </p>
        )
      }
    >
      {/* A new key drops page state, such as filters, that belongs to the previous organization. */}
      <main
        key={org.organization_id}
        className="mx-auto w-full max-w-[84rem] px-4 pb-16 pt-7 lg:px-8"
      >
        {org.support_until && (
          <SupportBanner name={org.organization_name} until={org.support_until} />
        )}
        {can("support.manage") && pathname !== "/app/support-access" && <OpenSupportNotice />}
        {can("billing.read") && pathname !== "/app/billing" && <BillingWarning />}
        {children}
      </main>
    </SideShell>
  );
}
