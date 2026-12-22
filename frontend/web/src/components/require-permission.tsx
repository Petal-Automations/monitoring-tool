"use client";

import type { ReactNode } from "react";

import type { Permission } from "@/lib/api";
import { useSession } from "@/lib/session";

/** Explains a missing permission. The API enforces the same rule by itself. */
export function RequirePermission({
  permission,
  children,
}: {
  permission: Permission;
  children: ReactNode;
}) {
  const { can, org } = useSession();
  if (can(permission)) return children;
  return (
    <div className="max-w-md py-10">
      <h1 className="text-xl font-semibold">You do not have access to this page</h1>
      <p className="mt-2 text-muted">
        Your role in {org.organization_name} is {org.role_name}. An administrator can change what
        that role may see.
      </p>
    </div>
  );
}
