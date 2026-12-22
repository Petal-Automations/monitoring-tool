"use client";

import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { EmployeeSearch } from "@/components/employee-search";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api, ApiError, type Policy, type Team } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useOrgChange, useOrgQuery } from "@/lib/use-org";

const lines = (text: string) => text.split(/[\s,]+/).filter(Boolean);

export function PolicyDialog({ policy, onClose }: { policy: Policy | null; onClose: () => void }) {
  const { org, can } = useSession();
  const change = useOrgChange();
  const canAssign = !policy?.is_default && can("employees.read") && can("employees.read_all");
  const [values, setValues] = useState({
    name: policy?.name ?? "",
    record_activity: policy?.record_activity ?? true,
    record_applications: policy?.record_applications ?? false,
    record_websites: policy?.record_websites ?? false,
    only_scheduled_hours: policy?.only_scheduled_hours ?? true,
    idle_after_minutes: policy?.idle_after_minutes ?? 5,
  });
  const [programs, setPrograms] = useState(policy?.excluded_applications.join("\n") ?? "");
  const [websites, setWebsites] = useState(policy?.excluded_websites.join("\n") ?? "");
  const [teams, setTeams] = useState(policy?.teams.map((t) => t.id) ?? []);
  const [people, setPeople] = useState(policy?.employees ?? []);
  // Set once the policy itself is saved, so a second attempt does not create it again.
  const [savedId, setSavedId] = useState(policy?.id);
  const set = (update: Partial<typeof values>) => setValues({ ...values, ...update });

  const save = useMutation({
    mutationFn: async () => {
      const body = {
        ...values,
        record_applications: values.record_activity && values.record_applications,
        record_websites: values.record_activity && values.record_websites,
        excluded_applications: lines(programs),
        excluded_websites: lines(websites),
      };
      const saved = await api<Policy>(savedId ? `/policies/${savedId}` : "/policies", {
        method: savedId ? "PATCH" : "POST",
        orgId: org.organization_id,
        body,
      });
      setSavedId(saved.id);
      await change(
        canAssign
          ? {
              method: "POST",
              path: `/policies/${saved.id}/assign`,
              body: { team_ids: teams, employee_ids: people.map((p) => p.id) },
            }
          : { method: "PATCH", path: `/policies/${saved.id}`, body: {} },
        "Policy saved",
      );
    },
    onSuccess: onClose,
  });
  const failure =
    save.error instanceof ApiError
      ? Object.entries(save.error.fields)
          .map(([field, message]) => `${field.replaceAll("_", " ")}: ${message}`)
          .join(". ") || save.error.message
      : save.error?.message;

  const check = (
    field: "record_activity" | "record_applications" | "record_websites" | "only_scheduled_hours",
    label: string,
    note: string,
  ) => (
    <label className="flex gap-2.5">
      <input
        type="checkbox"
        className="mt-1 size-4 shrink-0 accent-brand"
        disabled={field !== "record_activity" && !values.record_activity}
        checked={values[field]}
        onChange={(event) => set({ [field]: event.target.checked })}
      />
      <span>
        {label}
        <span className="block text-sm text-muted">{note}</span>
      </span>
    </label>
  );

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={policy ? `Edit ${policy.name}` : "Add policy"}
      description="When this changes what is recorded, each employee has to accept the new notice on their computer first."
    >
      <form
        className="grid gap-5"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        {failure && <Notice tone="danger">{failure}</Notice>}
        <TextField
          label="Name"
          required
          maxLength={80}
          value={values.name}
          onChange={(event) => set({ name: event.target.value })}
        />
        <fieldset className="grid gap-3">
          <legend className="mb-2 text-sm font-medium">What the agent records</legend>
          {check("record_activity", "Active, idle and break time", "Needed for attendance.")}
          {check("record_applications", "Programs in front", "Names only, never window titles.")}
          {check("record_websites", "Websites in front", "Domains only, in Edge and Chrome.")}
          {check(
            "only_scheduled_hours",
            "Only during working hours",
            "Nothing is recorded outside the schedule, on holidays or on leave.",
          )}
        </fieldset>
        <TextField
          label="Minutes without keyboard or mouse until time counts as idle"
          type="number"
          required
          min={1}
          max={60}
          value={values.idle_after_minutes}
          onChange={(event) => set({ idle_after_minutes: event.target.valueAsNumber })}
        />
        <List
          label="Programs that are never recorded"
          example="keepass.exe"
          value={programs}
          onChange={setPrograms}
        />
        <List
          label="Websites that are never recorded"
          example="bank.example, which also covers www.bank.example"
          value={websites}
          onChange={setWebsites}
        />
        {canAssign && <Assign teams={teams} setTeams={setTeams} />}
        {canAssign && (
          <div className="grid gap-3">
            <EmployeeSearch
              label="Employees with this policy"
              exclude={people.map((p) => p.id)}
              onPick={(e) => setPeople([...people, { id: e.id, name: e.full_name }])}
            />
            <ul className="flex flex-wrap gap-2">
              {people.map((p) => (
                <li key={p.id}>
                  <Button
                    size="sm"
                    variant="secondary"
                    aria-label={`Remove ${p.name}`}
                    onClick={() => setPeople(people.filter((x) => x.id !== p.id))}
                  >
                    {p.name} <span aria-hidden>×</span>
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <Button type="submit" className="justify-self-start" disabled={save.isPending}>
          Save policy
        </Button>
      </form>
    </Dialog>
  );
}

function List(props: {
  label: string;
  example: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="grid gap-1.5">
      <span className="text-sm font-medium">{props.label}</span>
      <textarea
        rows={2}
        className="w-full rounded-md border border-field bg-surface px-3 py-2"
        value={props.value}
        onChange={(event) => props.onChange(event.target.value)}
      />
      <span className="text-sm text-muted">One on each line, such as {props.example}.</span>
    </label>
  );
}

function Assign({ teams, setTeams }: { teams: string[]; setTeams: (ids: string[]) => void }) {
  const all = useOrgQuery<Team[]>("/teams");
  if (!all.data?.length) return null;
  return (
    <fieldset className="grid gap-2">
      <legend className="mb-1.5 text-sm font-medium">Teams with this policy</legend>
      {all.data.map((team) => (
        <label key={team.id} className="flex items-center gap-2.5">
          <input
            type="checkbox"
            className="size-4 accent-brand"
            checked={teams.includes(team.id)}
            onChange={(event) =>
              setTeams(
                event.target.checked ? [...teams, team.id] : teams.filter((id) => id !== team.id),
              )
            }
          />
          {team.name}
        </label>
      ))}
    </fieldset>
  );
}
