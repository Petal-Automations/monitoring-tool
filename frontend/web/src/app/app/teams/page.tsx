"use client";

import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { Department, Employee, Location, Page, Team } from "@/lib/api";
import { useSession } from "@/lib/session";
import { timeZones } from "@/lib/time-zones";
import { blankToNull, useOrgChange, useOrgQuery } from "@/lib/use-org";

const people = (count: number) => `${count} ${count === 1 ? "person" : "people"}`;
const name = z.string().trim().min(1, "Enter a name").max(80);

export default function TeamsPage() {
  return (
    <RequirePermission permission="employees.read">
      <Teams />
    </RequirePermission>
  );
}

type Editing =
  | { kind: "team"; row: Team | null }
  | { kind: "department"; row: Department | null }
  | { kind: "location"; row: Location | null };

function Teams() {
  const { can } = useSession();
  const canManage = can("structure.manage");
  const teams = useOrgQuery<Team[]>("/teams");
  const departments = useOrgQuery<Department[]>("/departments");
  const locations = useOrgQuery<Location[]>("/locations");
  const [editing, setEditing] = useState<Editing | null>(null);
  const close = () => setEditing(null);

  const actions = (item: Editing & { row: { id: string; name: string } }) =>
    canManage && (
      <span className="flex gap-2">
        <Button
          size="sm"
          variant="secondary"
          aria-label={`Edit ${item.kind} ${item.row.name}`}
          onClick={() => setEditing(item)}
        >
          Edit
        </Button>
        <DeleteButton
          path={`/${item.kind}s/${item.row.id}`}
          label={`Delete ${item.kind} ${item.row.name}`}
          message={`${item.row.name} deleted`}
        />
      </span>
    );
  const add = (kind: Editing["kind"]) =>
    canManage && (
      <Button variant="secondary" onClick={() => setEditing({ kind, row: null })}>
        Add {kind}
      </Button>
    );

  return (
    <>
      <PageHeader
        title="Teams"
        description="A team lead with a manager or supervisor role sees the people in that team only."
      />
      <div className="grid gap-10">
        <Section title="Teams" action={add("team")}>
          <LoadState query={teams}>
            {(rows) => (
              <Rows
                rows={rows}
                empty="There are no teams yet."
                detail={(t) =>
                  [
                    t.department_name,
                    people(t.employee_count),
                    t.leads.length
                      ? `led by ${t.leads.map((l) => l.full_name).join(", ")}`
                      : "no lead",
                  ]
                    .filter(Boolean)
                    .join(" · ")
                }
                actions={(row) => actions({ kind: "team", row })}
              />
            )}
          </LoadState>
        </Section>
        <div className="grid gap-10 lg:grid-cols-2">
          <Section title="Departments" action={add("department")}>
            <LoadState query={departments}>
              {(rows) => (
                <Rows
                  rows={rows}
                  empty="There are no departments yet."
                  detail={(d) => people(d.employee_count)}
                  actions={(row) => actions({ kind: "department", row })}
                />
              )}
            </LoadState>
          </Section>
          <Section title="Locations" action={add("location")}>
            <LoadState query={locations}>
              {(rows) => (
                <Rows
                  rows={rows}
                  empty="There are no locations yet. Everyone uses the organization time zone."
                  detail={(l) => l.timezone}
                  actions={(row) => actions({ kind: "location", row })}
                />
              )}
            </LoadState>
          </Section>
        </div>
      </div>
      {editing?.kind === "team" && (
        <TeamDialog team={editing.row} departments={departments.data ?? []} onClose={close} />
      )}
      {editing?.kind === "department" && (
        <DepartmentDialog department={editing.row} onClose={close} />
      )}
      {editing?.kind === "location" && <LocationDialog location={editing.row} onClose={close} />}
    </>
  );
}

function Section(props: { title: string; action: React.ReactNode; children: React.ReactNode }) {
  return (
    <section aria-label={props.title}>
      <div className="mb-3 flex min-h-10 items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{props.title}</h2>
        {props.action}
      </div>
      {props.children}
    </section>
  );
}

function Rows<T extends { id: string; name: string }>(props: {
  rows: T[];
  empty: string;
  detail: (row: T) => string;
  actions: (row: T) => React.ReactNode;
}) {
  return (
    <Panel>
      {props.rows.length === 0 ? (
        <p className="px-5 py-8 text-center text-muted">{props.empty}</p>
      ) : (
        <ul className="divide-y divide-line">
          {props.rows.map((row) => (
            <li
              key={row.id}
              className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5"
            >
              <div className="min-w-0">
                <p className="font-medium [overflow-wrap:anywhere]">{row.name}</p>
                <p className="text-sm text-muted">{props.detail(row)}</p>
              </div>
              {props.actions(row)}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

const teamSchema = z.object({ name, department_id: z.string() });

function TeamDialog(props: { team: Team | null; departments: Department[]; onClose: () => void }) {
  const { team } = props;
  const { can } = useSession();
  const change = useOrgChange();
  const [leads, setLeads] = useState(
    team?.leads.map((l) => ({ id: l.employee_id, name: l.full_name })) ?? [],
  );
  const [search, setSearch] = useState("");

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title={team ? `Edit ${team.name}` : "Add team"}
      description="Assign people to a team from the Employees page."
    >
      <ApiForm
        schema={teamSchema}
        defaults={{ name: team?.name ?? "", department_id: team?.department_id ?? "" }}
        submitLabel={team ? "Save team" : "Add team"}
        onSubmit={async (values) => {
          await change(
            {
              method: team ? "PATCH" : "POST",
              path: team ? `/teams/${team.id}` : "/teams",
              body: { ...blankToNull(values), lead_ids: leads.map((l) => l.id) },
            },
            team ? "Team saved" : "Team added",
          );
          props.onClose();
        }}
      >
        {(form, error) => (
          <>
            <TextField label="Name" error={error("name")} {...form.register("name")} />
            <SelectField label="Department" {...form.register("department_id")}>
              <option value="">None</option>
              {props.departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </SelectField>
            {can("employees.read_all") && (
              <div className="grid gap-3">
                <TextField
                  label="Team leads"
                  type="search"
                  placeholder="Search employees to add"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
                {search.trim() && (
                  <LeadResults
                    search={search.trim()}
                    exclude={leads.map((l) => l.id)}
                    onPick={(e) => {
                      setLeads([...leads, { id: e.id, name: e.full_name }]);
                      setSearch("");
                    }}
                  />
                )}
                {leads.length > 0 && (
                  <ul className="flex flex-wrap gap-2">
                    {leads.map((l) => (
                      <li key={l.id}>
                        <Button
                          size="sm"
                          variant="secondary"
                          aria-label={`Remove lead ${l.name}`}
                          onClick={() => setLeads(leads.filter((x) => x.id !== l.id))}
                        >
                          {l.name} <span aria-hidden>×</span>
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </>
        )}
      </ApiForm>
    </Dialog>
  );
}

function LeadResults(props: {
  search: string;
  exclude: string[];
  onPick: (employee: Employee) => void;
}) {
  const found = useOrgQuery<Page<Employee>>("/employees", { search: props.search, page_size: 6 });
  const items = found.data?.items.filter((e) => !props.exclude.includes(e.id));
  if (found.isError) return <p role="alert">{found.error.message}</p>;
  if (!items) return <p role="status">Searching…</p>;
  if (items.length === 0) return <p className="text-sm text-muted">Nobody matches.</p>;
  return (
    <ul className="grid gap-1">
      {items.map((e) => (
        <li key={e.id}>
          <Button
            size="sm"
            variant="ghost"
            className="w-full justify-start"
            onClick={() => props.onPick(e)}
          >
            Add {e.full_name}
          </Button>
        </li>
      ))}
    </ul>
  );
}

function DepartmentDialog(props: { department: Department | null; onClose: () => void }) {
  const { department } = props;
  const change = useOrgChange();
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title={department ? `Edit ${department.name}` : "Add department"}
      description="Departments group teams and employees in reports."
    >
      <ApiForm
        schema={z.object({ name })}
        defaults={{ name: department?.name ?? "" }}
        submitLabel={department ? "Save department" : "Add department"}
        onSubmit={async (body) => {
          await change(
            {
              method: department ? "PATCH" : "POST",
              path: department ? `/departments/${department.id}` : "/departments",
              body,
            },
            department ? "Department saved" : "Department added",
          );
          props.onClose();
        }}
      >
        {(form, error) => (
          <TextField label="Name" error={error("name")} {...form.register("name")} />
        )}
      </ApiForm>
    </Dialog>
  );
}

function LocationDialog(props: { location: Location | null; onClose: () => void }) {
  const { location } = props;
  const change = useOrgChange();
  const local = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const current = location?.timezone ?? local;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title={location ? `Edit ${location.name}` : "Add location"}
      description="Working hours and dates follow the time zone of the location."
    >
      <ApiForm
        schema={z.object({ name, timezone: z.string() })}
        defaults={{ name: location?.name ?? "", timezone: current }}
        submitLabel={location ? "Save location" : "Add location"}
        onSubmit={async (body) => {
          await change(
            {
              method: location ? "PATCH" : "POST",
              path: location ? `/locations/${location.id}` : "/locations",
              body,
            },
            location ? "Location saved" : "Location added",
          );
          props.onClose();
        }}
      >
        {(form, error) => (
          <>
            <TextField label="Name" error={error("name")} {...form.register("name")} />
            <SelectField label="Time zone" error={error("timezone")} {...form.register("timezone")}>
              {timeZones(current).map((zone) => (
                <option key={zone}>{zone}</option>
              ))}
            </SelectField>
          </>
        )}
      </ApiForm>
    </Dialog>
  );
}
