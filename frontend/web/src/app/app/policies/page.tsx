"use client";

import { useState } from "react";

import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/feedback";
import { CheckedList, PageHeader, Panel } from "@/components/ui/panel";
import type { Policy } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useOrgQuery } from "@/lib/use-org";
import { PolicyDialog } from "./policy-dialog";

export default function PoliciesPage() {
  return (
    <RequirePermission permission="policies.read">
      <Policies />
    </RequirePermission>
  );
}

function whoHas(policy: Policy) {
  if (policy.is_default) return "Everyone without another policy";
  const names = [...policy.teams, ...policy.employees].map((target) => target.name);
  return names.join(", ") || "Nobody yet";
}

function Policies() {
  const { can } = useSession();
  const canManage = can("policies.manage");
  const policies = useOrgQuery<Policy[]>("/policies");
  const [editing, setEditing] = useState<Policy | "new" | null>(null);
  return (
    <>
      <PageHeader
        title="Monitoring"
        description="A policy decides what the agent records. An employee's own policy comes before the one of the team, and that before the default."
        action={canManage && <Button onClick={() => setEditing("new")}>Add policy</Button>}
      />
      <LoadState query={policies}>
        {(rows) => (
          <Panel>
            <ul className="divide-y divide-line">
              {rows.map((p) => (
                <li
                  key={p.id}
                  aria-label={p.name}
                  className="flex flex-wrap items-start justify-between gap-4 p-5 sm:p-6"
                >
                  <div className="min-w-0 flex-1">
                    <h2 className="flex items-center gap-2 font-semibold">
                      {p.name}
                      {p.is_default && <Badge tone="brand">Default</Badge>}
                    </h2>
                    <p className="text-sm text-muted">{whoHas(p)}</p>
                    <h3 className="mt-3 text-sm font-medium">What employees are told</h3>
                    <CheckedList lines={p.data_collected} className="mt-2 text-sm" />
                  </div>
                  {canManage && (
                    <span className="flex gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        aria-label={`Edit ${p.name}`}
                        onClick={() => setEditing(p)}
                      >
                        Edit
                      </Button>
                      {!p.is_default && (
                        <DeleteButton
                          path={`/policies/${p.id}`}
                          label={`Delete ${p.name}`}
                          message={`${p.name} deleted`}
                        />
                      )}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </LoadState>
      {editing && (
        <PolicyDialog
          policy={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}
