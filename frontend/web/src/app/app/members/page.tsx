"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type Member, type Page, type Role } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

export default function MembersPage() {
  return (
    <RequirePermission permission="members.read">
      <Members />
    </RequirePermission>
  );
}

function Members() {
  const { org, user, can } = useSession();
  const orgId = org.organization_id;
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [roleId, setRoleId] = useState("");
  const [editing, setEditing] = useState<Member | null>(null);
  const term = useDeferredValue(search.trim());

  const members = useQuery({
    queryKey: [orgId, "members", { page, term, roleId }],
    queryFn: () =>
      api<Page<Member>>("/members", { orgId, query: { page, search: term, role_id: roleId } }),
    placeholderData: keepPreviousData,
  });
  const roles = useQuery({
    queryKey: [orgId, "roles"],
    queryFn: () => api<Role[]>("/roles", { orgId }),
    enabled: can("roles.read"),
  });
  const canEdit = can("members.manage") && can("roles.read");

  return (
    <>
      <PageHeader
        title="Access"
        description="People who can sign in, and the role each one has. Invite someone from the Employees page."
      />
      <div className="mb-5 grid max-w-2xl gap-4 sm:grid-cols-2">
        <TextField
          label="Search"
          type="search"
          placeholder="Name or email"
          maxLength={100}
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
        />
        {can("roles.read") && (
          <SelectField
            label="Role"
            value={roleId}
            onChange={(event) => {
              setRoleId(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All roles</option>
            {roles.data?.map((role) => (
              <option key={role.id} value={role.id}>
                {role.name}
              </option>
            ))}
          </SelectField>
        )}
      </div>
      <DataTable
        label="Members"
        query={members}
        rowKey={(m) => m.id}
        onPage={setPage}
        empty={term || roleId ? "No member matches these filters." : "There are no members yet."}
        columns={[
          {
            header: "Name",
            cell: (m) => (
              <>
                <span className="font-medium">{m.full_name}</span>
                {m.user_id === user.id && <span className="text-muted"> (you)</span>}
                <span className="block text-sm text-muted">{m.email}</span>
              </>
            ),
          },
          {
            header: "Role",
            cell: (m) => <Badge tone={m.is_owner ? "brand" : "plain"}>{m.role_name}</Badge>,
          },
          {
            header: "Joined",
            cell: (m) => formatDateTime(m.joined_at),
            className: "whitespace-nowrap tabular-nums text-muted",
          },
          ...(canEdit
            ? [
                {
                  header: "",
                  className: "text-right",
                  cell: (m: Member) => (
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={`Manage ${m.full_name}`}
                      onClick={() => setEditing(m)}
                    >
                      Manage
                    </Button>
                  ),
                },
              ]
            : []),
        ]}
      />
      {editing && (
        <MemberDialog
          key={editing.id}
          member={editing}
          roles={roles.data ?? []}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}

function MemberDialog({
  member,
  roles,
  onClose,
}: {
  member: Member;
  roles: Role[];
  onClose: () => void;
}) {
  const { org, user } = useSession();
  const orgId = org.organization_id;
  const queryClient = useQueryClient();
  const [roleId, setRoleId] = useState(member.role_id);
  const [confirming, setConfirming] = useState(false);

  function done(message: string) {
    toast.success(message);
    onClose();
    void queryClient.invalidateQueries({ queryKey: [orgId] });
    if (member.user_id === user.id) void queryClient.invalidateQueries({ queryKey: ["me"] });
  }
  const onError = (error: Error) => toast.error(error.message);
  const change = useMutation({
    mutationFn: () =>
      api(`/members/${member.id}`, { method: "PATCH", orgId, body: { role_id: roleId } }),
    onSuccess: () => done("Role changed"),
    onError,
  });
  const remove = useMutation({
    mutationFn: () => api(`/members/${member.id}`, { method: "DELETE", orgId }),
    onSuccess: () => done("Member removed"),
    onError,
  });

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={member.full_name}
      description={member.email}
    >
      {confirming ? (
        <div className="grid gap-5">
          <p>
            {member.full_name} loses access to {org.organization_name} at once. Their audit history
            stays.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setConfirming(false)}>
              Keep member
            </Button>
            <Button variant="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>
              Remove member
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid gap-6">
          <SelectField
            label="Role"
            value={roleId}
            onChange={(event) => setRoleId(event.target.value)}
          >
            {roles.map((role) => (
              <option key={role.id} value={role.id}>
                {role.name}
              </option>
            ))}
          </SelectField>
          <div className="flex flex-wrap justify-between gap-2">
            <Button variant="secondary" onClick={() => setConfirming(true)}>
              Remove…
            </Button>
            <Button
              disabled={roleId === member.role_id || change.isPending}
              onClick={() => change.mutate()}
            >
              Change role
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}
