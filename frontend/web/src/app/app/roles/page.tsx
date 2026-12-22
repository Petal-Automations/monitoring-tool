"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type Permission, type Role, type Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";

type PermissionInfo = Schemas["PermissionOut"];

export default function RolesPage() {
  return (
    <RequirePermission permission="roles.read">
      <Roles />
    </RequirePermission>
  );
}

function Roles() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const [editing, setEditing] = useState<Role | "new" | null>(null);
  const roles = useQuery({
    queryKey: [orgId, "roles"],
    queryFn: () => api<Role[]>("/roles", { orgId }),
  });
  const permissions = useQuery({
    queryKey: [orgId, "permissions"],
    queryFn: () => api<PermissionInfo[]>("/roles/permissions", { orgId }),
    staleTime: Infinity,
  });
  const failed = roles.error ?? permissions.error;

  return (
    <>
      <PageHeader
        title="Roles"
        description="A role decides what its members can see and change."
        action={
          can("roles.manage") && <Button onClick={() => setEditing("new")}>Create role</Button>
        }
      />
      {failed && <Notice tone="danger">{failed.message}</Notice>}
      {!failed && !roles.data && <p role="status">Loading…</p>}
      {roles.data && permissions.data && (
        <Panel>
          <ul className="divide-y divide-line">
            {roles.data.map((role) => (
              <li
                key={role.id}
                className="flex flex-wrap items-start justify-between gap-4 px-5 py-4"
              >
                <div className="min-w-0 max-w-2xl">
                  <h2 className="flex flex-wrap items-center gap-2 font-semibold">
                    {role.name}
                    {role.is_system && <Badge>Built in</Badge>}
                  </h2>
                  <p className="mt-1 text-sm text-muted">
                    {role.permissions.length === permissions.data.length
                      ? "Every permission"
                      : permissions.data
                          .filter((p) => role.permissions.includes(p.key))
                          .map((p) => p.description)
                          .join(". ") || "No permissions"}
                  </p>
                </div>
                <div className="flex items-center gap-4">
                  <span className="text-sm tabular-nums text-muted">
                    {role.member_count} {role.member_count === 1 ? "member" : "members"}
                  </span>
                  {can("roles.manage") && role.key !== "owner" && (
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={`Edit ${role.name}`}
                      onClick={() => setEditing(role)}
                    >
                      Edit
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      )}
      {editing && permissions.data && (
        <RoleDialog
          role={editing === "new" ? null : editing}
          permissions={permissions.data}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}

function RoleDialog({
  role,
  permissions,
  onClose,
}: {
  role: Role | null;
  permissions: PermissionInfo[];
  onClose: () => void;
}) {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const queryClient = useQueryClient();
  const [name, setName] = useState(role?.name ?? "");
  const [selected, setSelected] = useState<Permission[]>(role?.permissions ?? []);

  function done(message: string) {
    toast.success(message);
    onClose();
    void queryClient.invalidateQueries({ queryKey: [orgId] });
    void queryClient.invalidateQueries({ queryKey: ["me"] });
  }
  const onError = (error: Error) => toast.error(error.message);
  const save = useMutation({
    mutationFn: () =>
      api(role ? `/roles/${role.id}` : "/roles", {
        method: role ? "PATCH" : "POST",
        orgId,
        body: { name, permissions: selected },
      }),
    onSuccess: () => done(role ? "Role saved" : "Role created"),
    onError,
  });
  const remove = useMutation({
    mutationFn: () => api(`/roles/${role?.id}`, { method: "DELETE", orgId }),
    onSuccess: () => done("Role deleted"),
    onError,
  });

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={role ? `Edit ${role.name}` : "Create role"}
      description="Changes apply to every member with this role on their next request."
    >
      <form
        className="grid gap-6"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <TextField
          label="Name"
          required
          minLength={2}
          maxLength={80}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <fieldset className="grid gap-1">
          <legend className="mb-1.5 text-sm font-medium">Permissions</legend>
          {permissions.map((p) => (
            <label key={p.key} className="flex items-start gap-3 py-1 has-disabled:text-muted">
              <input
                type="checkbox"
                className="mt-1 size-4 accent-brand"
                checked={selected.includes(p.key)}
                disabled={!can(p.key)}
                onChange={(event) =>
                  setSelected(
                    event.target.checked
                      ? [...selected, p.key]
                      : selected.filter((k) => k !== p.key),
                  )
                }
              />
              {p.description}
            </label>
          ))}
        </fieldset>
        <div className="flex flex-wrap justify-end gap-2">
          {role && !role.is_system && (
            <Button
              variant="secondary"
              className="mr-auto"
              disabled={role.member_count > 0 || remove.isPending}
              title={role.member_count > 0 ? "Move its members to another role first" : undefined}
              onClick={() => remove.mutate()}
            >
              Delete role
            </Button>
          )}
          <Button type="submit" disabled={save.isPending}>
            {role ? "Save role" : "Create role"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
