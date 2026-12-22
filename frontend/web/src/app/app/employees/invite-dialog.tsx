"use client";

import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SelectField } from "@/components/ui/field";
import type { Employee, Role } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useOrgAction, useOrgQuery } from "@/lib/use-org";

export function InviteDialog({ employee, onClose }: { employee: Employee; onClose: () => void }) {
  const { org, can } = useSession();
  const roles = useOrgQuery<Role[]>("/roles");
  const [chosen, setChosen] = useState("");
  const invite = useOrgAction(onClose);

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Invite ${employee.full_name}`}
      description={`We email a link to ${employee.work_email}. It works once, for 7 days.`}
    >
      <LoadState query={roles}>
        {(all) => {
          // The API refuses a role with more access than the person who invites.
          const allowed = all.filter(
            (r) => r.permissions.every(can) && (r.key !== "owner" || org.role_key === "owner"),
          );
          const roleId = chosen || allowed.find((r) => r.key === "employee")?.id || "";
          return (
            <div className="grid gap-6">
              <SelectField
                label="Role"
                hint="Employees see only their own record. Managers see the teams they lead."
                value={roleId}
                onChange={(event) => setChosen(event.target.value)}
              >
                {allowed.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </SelectField>
              <Button
                className="justify-self-end"
                disabled={!roleId || invite.isPending}
                onClick={() =>
                  invite.mutate({
                    method: "POST",
                    path: "/employees/invitations",
                    body: { employee_id: employee.id, role_id: roleId },
                    message: `Invitation sent to ${employee.work_email}`,
                  })
                }
              >
                Send invitation
              </Button>
            </div>
          );
        }}
      </LoadState>
    </Dialog>
  );
}
