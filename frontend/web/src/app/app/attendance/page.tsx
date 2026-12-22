"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useDeferredValue, useState } from "react";
import { z } from "zod";

import { AttendanceSummary, presence, StatusBadges } from "@/components/attendance";
import { ApiForm } from "@/components/auth-form";
import { DayField, TeamField } from "@/components/day-field";
import { DeleteButton } from "@/components/delete-button";
import { EmployeeSearch } from "@/components/employee-search";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type AttendanceDay, type Employee, type Leave, type Page } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { addDays, formatDuration, today } from "@/lib/time";
import { useOrgChange } from "@/lib/use-org";

export default function AttendancePage() {
  return (
    <RequirePermission permission="attendance.read">
      <Suspense>
        <Attendance />
      </Suspense>
    </RequirePermission>
  );
}

function Attendance() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const asked = useSearchParams().get("day");
  const [day, setDay] = useState(() =>
    asked && /^\d{4}-\d\d-\d\d$/.test(asked) ? asked : today(),
  );
  const [teamId, setTeamId] = useState("");
  const [text, setText] = useState("");
  const [page, setPage] = useState(1);
  const [addingLeave, setAddingLeave] = useState(false);
  const search = useDeferredValue(text.trim());
  const rows = useQuery({
    queryKey: [orgId, "attendance", { day, teamId, search, page }],
    queryFn: () =>
      api<Page<AttendanceDay>>("/attendance", {
        orgId,
        query: { day, team_id: teamId, search, page },
      }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });

  return (
    <>
      <PageHeader
        title="Attendance"
        description="Attendance runs from the first to the last activity of the day. It is not the same as productive work."
        action={
          can("attendance.manage") &&
          can("employees.read") && (
            <Button variant="secondary" onClick={() => setAddingLeave(true)}>
              Add leave
            </Button>
          )
        }
      />
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <DayField
          label="Day"
          value={day}
          onChange={(value) => {
            setDay(value);
            setPage(1);
          }}
        />
        <TeamField
          value={teamId}
          onChange={(value) => {
            setTeamId(value);
            setPage(1);
          }}
        />
        <TextField
          label="Search"
          type="search"
          placeholder="Employee name"
          maxLength={100}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setPage(1);
          }}
        />
      </div>
      <div className="mb-6">
        <AttendanceSummary day={day} teamId={teamId} />
      </div>
      <DataTable
        label="Attendance"
        query={rows}
        rowKey={(r) => r.employee_id}
        onPage={setPage}
        empty={
          search || teamId ? "Nobody matches these filters." : "There are no active employees yet."
        }
        columns={[
          {
            header: "Employee",
            cell: (r) => (
              <Link
                className="font-medium text-brand underline"
                href={`/app/attendance/day?employee=${r.employee_id}&day=${r.day}`}
              >
                {r.employee_name}
              </Link>
            ),
          },
          { header: "Status", cell: (r) => <StatusBadges entry={r} /> },
          {
            header: "Present",
            cell: (r) => presence(r),
            className: "tabular-nums whitespace-nowrap",
          },
          ...(["active", "idle", "break"] as const).map((kind) => ({
            header: { active: "Active", idle: "Idle", break: "Breaks" }[kind],
            cell: (r: AttendanceDay) =>
              r.status === "present" ? formatDuration(r[`${kind}_seconds`]) : "",
            className: "tabular-nums whitespace-nowrap",
          })),
        ]}
      />
      <LeaveList day={day} canManage={can("attendance.manage")} />
      {addingLeave && <LeaveDialog day={day} onClose={() => setAddingLeave(false)} />}
    </>
  );
}

function LeaveList({ day, canManage }: { day: string; canManage: boolean }) {
  const orgId = useSession().org.organization_id;
  const [page, setPage] = useState(1);
  const last = addDays(day, 30);
  const leave = useQuery({
    queryKey: [orgId, "leave", { day, page }],
    queryFn: () =>
      api<Page<Leave>>("/leave", { orgId, query: { first_day: day, last_day: last, page } }),
    placeholderData: keepPreviousData,
  });
  return (
    <section className="mt-10" aria-label="Leave">
      <h2 className="mb-3 text-lg font-semibold">Leave until {formatDay(last)}</h2>
      <DataTable
        label="Leave"
        query={leave}
        rowKey={(l) => l.id}
        onPage={setPage}
        empty="Nobody has leave in this time."
        columns={[
          { header: "Employee", cell: (l) => l.employee_name, className: "font-medium" },
          {
            header: "Days",
            cell: (l) =>
              l.first_day === l.last_day
                ? formatDay(l.first_day)
                : `${formatDay(l.first_day)} to ${formatDay(l.last_day)}`,
            className: "tabular-nums",
          },
          { header: "Kind", cell: (l) => (l.kind === "paid" ? "Paid" : "Unpaid") },
          {
            header: "",
            className: "text-right",
            cell: (l) =>
              canManage && (
                <DeleteButton
                  path={`/leave/${l.id}`}
                  label={`Delete leave of ${l.employee_name}`}
                  message="Leave deleted"
                />
              ),
          },
        ]}
      />
    </section>
  );
}

const leaveSchema = z
  .object({ first_day: z.string().min(1, "Choose a date"), last_day: z.string(), kind: z.string() })
  .refine((v) => v.last_day >= v.first_day, {
    path: ["last_day"],
    message: "The last day must not be before the first",
  });

function LeaveDialog({ day, onClose }: { day: string; onClose: () => void }) {
  const change = useOrgChange();
  const [employee, setEmployee] = useState<Employee | null>(null);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={employee ? `Leave for ${employee.full_name}` : "Add leave"}
      description="Nothing about activity is recorded on days of leave, unless the policy records at any time."
    >
      {employee ? (
        <ApiForm
          schema={leaveSchema}
          defaults={{ first_day: day, last_day: day, kind: "paid" }}
          submitLabel="Add leave"
          onSubmit={async (values) => {
            await change(
              { method: "POST", path: "/leave", body: { ...values, employee_id: employee.id } },
              "Leave added",
            );
            onClose();
          }}
        >
          {(form, error) => (
            <>
              <TextField
                label="First day"
                type="date"
                error={error("first_day")}
                {...form.register("first_day")}
              />
              <TextField
                label="Last day"
                type="date"
                error={error("last_day")}
                {...form.register("last_day")}
              />
              <SelectField label="Kind" {...form.register("kind")}>
                <option value="paid">Paid</option>
                <option value="unpaid">Unpaid</option>
              </SelectField>
            </>
          )}
        </ApiForm>
      ) : (
        <EmployeeSearch label="Who has leave?" onPick={setEmployee} />
      )}
    </Dialog>
  );
}
