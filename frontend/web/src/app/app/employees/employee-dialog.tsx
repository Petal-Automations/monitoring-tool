"use client";

import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SelectField, TextField } from "@/components/ui/field";
import type { Department, Employee, Location, Schedule, Team } from "@/lib/api";
import { blankToNull, useOrgAction, useOrgChange, useOrgQuery } from "@/lib/use-org";
import { Erasure } from "./erasure";

const schema = z.object({
  full_name: z.string().trim().min(2, "Enter the full name").max(120),
  work_email: z.email("Enter a valid email address"),
  employee_code: z.string().trim().max(40),
  job_title: z.string().trim().max(80),
  department_id: z.string(),
  team_id: z.string(),
  location_id: z.string(),
  schedule_id: z.string(),
  hired_on: z.string(),
});

export function EmployeeDialog({
  employee,
  onClose,
}: {
  employee: Employee | null;
  onClose: () => void;
}) {
  const departments = useOrgQuery<Department[]>("/departments");
  const teams = useOrgQuery<Team[]>("/teams");
  const locations = useOrgQuery<Location[]>("/locations");
  const schedules = useOrgQuery<Schedule[]>("/schedules");
  const change = useOrgChange();
  const ready = departments.data && teams.data && locations.data && schedules.data;
  const failed = departments.error ?? teams.error ?? locations.error ?? schedules.error;
  const standard = schedules.data?.find((s) => s.is_default)?.name;

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={employee ? employee.full_name : "Add employee"}
      description={
        employee
          ? "Changing the work email cancels an open invitation."
          : "This creates a record. You can invite the person to sign in afterwards."
      }
    >
      {failed && <p role="alert">{failed.message}</p>}
      {!failed && !ready && <p role="status">Loading…</p>}
      {ready && (
        <>
          <ApiForm
            schema={schema}
            defaults={{
              full_name: employee?.full_name ?? "",
              work_email: employee?.work_email ?? "",
              employee_code: employee?.employee_code ?? "",
              job_title: employee?.job_title ?? "",
              department_id: employee?.department_id ?? "",
              team_id: employee?.team_id ?? "",
              location_id: employee?.location_id ?? "",
              schedule_id: employee?.schedule_id ?? "",
              hired_on: employee?.hired_on ?? "",
            }}
            submitLabel={employee ? "Save employee" : "Add employee"}
            onSubmit={async (values) => {
              await change(
                {
                  method: employee ? "PATCH" : "POST",
                  path: employee ? `/employees/${employee.id}` : "/employees",
                  body: blankToNull(values),
                },
                employee ? "Employee saved" : "Employee added",
              );
              onClose();
            }}
          >
            {(form, error) => (
              <div className="grid gap-4 sm:grid-cols-2">
                <TextField
                  label="Full name"
                  error={error("full_name")}
                  {...form.register("full_name")}
                />
                <TextField
                  label="Work email"
                  type="email"
                  error={error("work_email")}
                  {...form.register("work_email")}
                />
                <TextField
                  label="Employee code"
                  error={error("employee_code")}
                  {...form.register("employee_code")}
                />
                <TextField
                  label="Job title"
                  error={error("job_title")}
                  {...form.register("job_title")}
                />
                <SelectField label="Department" {...form.register("department_id")}>
                  <option value="">None</option>
                  {departments.data.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </SelectField>
                <SelectField label="Team" {...form.register("team_id")}>
                  <option value="">None</option>
                  {teams.data.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </SelectField>
                <SelectField label="Location" {...form.register("location_id")}>
                  <option value="">None, use the organization time zone</option>
                  {locations.data.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
                </SelectField>
                <SelectField label="Work schedule" {...form.register("schedule_id")}>
                  <option value="">Default ({standard})</option>
                  {schedules.data.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </SelectField>
                <TextField label="Start date" type="date" {...form.register("hired_on")} />
              </div>
            )}
          </ApiForm>
          {employee && <StatusControl employee={employee} onClose={onClose} />}
        </>
      )}
    </Dialog>
  );
}

function StatusControl({ employee, onClose }: { employee: Employee; onClose: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const action = useOrgAction(onClose);
  const path = `/employees/${employee.id}`;

  return (
    <div className="mt-6 border-t border-line pt-5">
      {employee.status === "inactive" ? (
        <div className="grid gap-5">
          <Button
            variant="secondary"
            className="justify-self-start"
            disabled={action.isPending}
            onClick={() =>
              action.mutate({
                method: "PATCH",
                path,
                body: { status: "active" },
                message: "Employee activated",
              })
            }
          >
            Activate employee
          </Button>
          <Erasure employee={employee} onDone={onClose} />
        </div>
      ) : confirming ? (
        <div className="grid gap-3">
          <p>{employee.full_name} can no longer sign in here. Their records stay.</p>
          <div className="flex gap-2">
            <Button
              variant="danger"
              disabled={action.isPending}
              onClick={() =>
                action.mutate({ method: "DELETE", path, message: "Employee deactivated" })
              }
            >
              Deactivate employee
            </Button>
            <Button variant="secondary" onClick={() => setConfirming(false)}>
              Keep active
            </Button>
          </div>
        </div>
      ) : (
        <Button variant="secondary" onClick={() => setConfirming(true)}>
          Deactivate…
        </Button>
      )}
    </div>
  );
}
