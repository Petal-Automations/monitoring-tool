"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Empty, PageHeader, Panel, tableHead } from "@/components/ui/panel";
import { api, type Notification, type NotificationSetting } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useSession } from "@/lib/session";
import { useNews } from "@/lib/use-news";
import { useOrgAction, useOrgQuery } from "@/lib/use-org";

const KINDS: Record<NotificationSetting["kind"], string> = {
  device_linked: "Someone links a computer",
  device_problem: "A computer reports a problem",
  device_silent: "No contact with a computer for three days",
  attendance_summary: "Late and missing people on the day before, each morning",
  subscription: "The subscription ends or a payment fails",
  support_access: "WorkPulse staff ask to look into the organization",
  report_ready: "A report or AI summary that you scheduled is ready",
};

export default function NotificationsPage() {
  const news = useNews();
  const read = useOrgAction();
  return (
    <>
      <PageHeader
        title="Notifications"
        description="What happened in the areas that your role covers. Messages are deleted after 90 days."
        action={
          !!news.data?.unread && (
            <Button
              variant="secondary"
              disabled={read.isPending}
              onClick={() =>
                read.mutate({
                  method: "POST",
                  path: "/notifications/read",
                  body: {},
                  message: "All marked as read",
                })
              }
            >
              Mark all as read
            </Button>
          )
        }
      />
      <div className="grid grid-cols-1 gap-8">
        <LoadState query={news}>{({ items }) => <Messages items={items} />}</LoadState>
        <Settings />
      </div>
    </>
  );
}

function Messages({ items }: { items: Notification[] }) {
  const orgId = useSession().org.organization_id;
  const queryClient = useQueryClient();
  const open = useMutation({
    mutationFn: (id: string) =>
      api("/notifications/read", { method: "POST", orgId, body: { ids: [id] } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [orgId, "/notifications"] }),
  });
  if (items.length === 0) {
    return (
      <Panel>
        <Empty>Nothing has happened yet.</Empty>
      </Panel>
    );
  }
  return (
    <Panel aria-label="Messages">
      <ul className="divide-y divide-line">
        {items.map((n) => (
          <li key={n.id} className="flex gap-3 px-5 py-4">
            <span
              aria-hidden
              className={cn("mt-2 size-2 shrink-0 rounded-full", !n.read_at && "bg-brand")}
            />
            <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
              <Link
                href={n.path}
                onClick={() => !n.read_at && open.mutate(n.id)}
                className={cn("hover:underline", !n.read_at && "font-semibold")}
              >
                {n.title}
                {!n.read_at && <span className="sr-only"> (unread)</span>}
              </Link>
              <p className="mt-0.5 whitespace-pre-line text-muted">{n.text}</p>
              <p className="mt-1 text-sm tabular-nums text-muted">{formatDateTime(n.created_at)}</p>
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Settings() {
  const settings = useOrgQuery<NotificationSetting[]>("/notifications/settings");
  const change = useOrgAction();
  const set = (next: NotificationSetting) =>
    change.mutate({
      method: "PATCH",
      path: "/notifications/settings",
      body: next,
      message: "Saved",
    });
  return (
    <section aria-label="Settings">
      <h2 className="text-lg font-semibold tracking-tight">How you hear about it</h2>
      <p className="mb-3 mt-1 max-w-prose text-muted">
        Only for you, and only for this organization. Emails about the security of your own account
        are always sent.
      </p>
      <LoadState query={settings}>
        {(rows) => (
          <Panel className="overflow-x-auto">
            <table className="w-full text-left" aria-label="Notification settings">
              <thead className={tableHead}>
                <tr>
                  <th scope="col" className="px-5 py-3 font-medium">
                    When
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Here
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Email
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((row) => (
                  <tr key={row.kind}>
                    <th scope="row" className="px-5 py-3 font-normal">
                      {KINDS[row.kind]}
                    </th>
                    {(["in_app", "email"] as const).map((way) => (
                      <td key={way} className="px-4 py-3">
                        <input
                          type="checkbox"
                          className="size-4 accent-brand"
                          aria-label={`${KINDS[row.kind]}: ${way === "email" ? "email" : "here"}`}
                          checked={row[way]}
                          disabled={change.isPending}
                          onChange={(event) => set({ ...row, [way]: event.target.checked })}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        )}
      </LoadState>
    </section>
  );
}
