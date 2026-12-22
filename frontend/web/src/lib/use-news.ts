"use client";

import { useQuery } from "@tanstack/react-query";

import { api, type Permission, type Schemas } from "./api";
import { useSession } from "./session";

/** Whoever has none of these is never told anything about the organization. */
export const NEWS_PERMISSIONS: Permission[] = [
  "devices.manage",
  "attendance.read",
  "billing.read",
  "support.manage",
  "reports.create",
];

export function useNews() {
  const orgId = useSession().org.organization_id;
  return useQuery({
    queryKey: [orgId, "/notifications"],
    queryFn: () =>
      api<Schemas["NotificationsOut"]>("/notifications", { orgId, query: { limit: 100 } }),
    refetchInterval: 60_000,
  });
}
