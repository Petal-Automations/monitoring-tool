"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { PersonName } from "@/components/avatar";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge, type Tone } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type Department, type Employee, type Page, type Team } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useOrgQuery } from "@/lib/use-org";
import { EmployeeDialog } from "./employee-dialog";
import { InviteDialog } from "./invite-dialog";

const ACCESS: Record<Employee["access"], string> = {
  none: "No account",
  invited: "Invited",
  invitation_expired: "Invitation expired",
  active: "Can sign in",
};

const ACCESS_TONE: Record<Employee["access"], Tone> = {
  none: "plain",
  invited: "brand",
  invitation_expired: "warn",
  active: "good",
};

export default function EmployeesPage() {
  return (
    <RequirePermission permission="employees.read">
      <Employees />
    </RequirePermission>
  );
}

function Employees() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const everyone = can("employees.read_all");
  const canManage = everyone && can("employees.manage");
  const canInvite = can("members.invite") && can("roles.read");
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState({
    search: "",
    department: "",
    team: "",
    status: "active",
  });
  const [editing, setEditing] = useState<Employee | "new" | null>(null);
  const [inviting, setInviting] = useState<Employee | null>(null);
  const search = useDeferredValue(filters.search.trim());
  const departments = useOrgQuery<Department[]>("/departments");
  const teams = useOrgQuery<Team[]>("/teams");

  const employees = useQuery({
    queryKey: [orgId, "employees", { ...filters, search, page }],
    queryFn: () =>
      api<Page<Employee>>("/employees", {
        orgId,
        query: {
          page,
          search,
          department_id: filters.department,
          team_id: filters.team,
          status: filters.status,
        },
      }),
    placeholderData: keepPreviousData,
  });

  function filter(change: Partial<typeof filters>) {
    setFilters({ ...filters, ...change });
    setPage(1);
  }
  const filtered = Boolean(
    search || filters.department || filters.team || filters.status !== "active",
  );

  return (
    <>
      <PageHeader
        title="Employees"
        description={
          everyone ? "Everyone whose work is recorded here." : "People in the teams you lead."
        }
        action={
          canManage && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden />
              Add employee
            </Button>
          )
        }
      />
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <TextField
          label="Search"
          type="search"
          placeholder="Name, email or code"
          maxLength={100}
          value={filters.search}
          onChange={(event) => filter({ search: event.target.value })}
        />
        <SelectField
          label="Department"
          value={filters.department}
          onChange={(event) => filter({ department: event.target.value })}
        >
          <option value="">All departments</option>
          {departments.data?.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Team"
          value={filters.team}
          onChange={(event) => filter({ team: event.target.value })}
        >
          <option value="">All teams</option>
          {teams.data?.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Status"
          value={filters.status}
          onChange={(event) => filter({ status: event.target.value })}
        >
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
        </SelectField>
      </div>
      <DataTable
        label="Employees"
        query={employees}
        rowKey={(e) => e.id}
        onPage={setPage}
        empty={
          filtered
            ? "No employee matches these filters."
            : everyone
              ? "There are no employees yet. Add the first one to send an invitation."
              : "You do not lead a team with employees yet."
        }
        columns={[
          {
            header: "Name",
            cell: (e) => (
              <PersonName
                name={e.full_name}
                detail={e.job_title ?? e.work_email}
                href={`/app/employees/details?employee=${e.id}`}
              />
            ),
          },
          { header: "Code", cell: (e) => e.employee_code ?? "", className: "tabular-nums" },
          {
            header: "Team",
            cell: (e) => (
              <>
                {e.team_name ?? <span className="text-muted">No team</span>}
                {e.department_name && (
                  <span className="block text-sm text-muted">{e.department_name}</span>
                )}
              </>
            ),
          },
          {
            header: "Account",
            cell: (e) => <Badge tone={ACCESS_TONE[e.access]}>{ACCESS[e.access]}</Badge>,
          },
          ...(canManage || canInvite
            ? [
                {
                  header: "",
                  className: "text-right",
                  cell: (e: Employee) => (
                    <span className="flex justify-end gap-2">
                      {canInvite && e.status === "active" && e.access !== "active" && (
                        <Button
                          size="sm"
                          variant="secondary"
                          aria-label={`Invite ${e.full_name}`}
                          onClick={() => setInviting(e)}
                        >
                          {e.access === "none" ? "Invite" : "Invite again"}
                        </Button>
                      )}
                      {canManage && (
                        <Button
                          size="sm"
                          variant="secondary"
                          aria-label={`Edit ${e.full_name}`}
                          onClick={() => setEditing(e)}
                        >
                          Edit
                        </Button>
                      )}
                    </span>
                  ),
                },
              ]
            : []),
        ]}
      />
      {editing && (
        <EmployeeDialog
          employee={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
      {inviting && <InviteDialog employee={inviting} onClose={() => setInviting(null)} />}
    </>
  );
}
