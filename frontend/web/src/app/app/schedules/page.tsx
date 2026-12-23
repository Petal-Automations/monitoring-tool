"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { Empty, PageHeader, Panel } from "@/components/ui/panel";
import type { Holiday, Location, Schedule } from "@/lib/api";
import { describeHours, formatDay, WEEKDAYS } from "@/lib/format";
import { useSession } from "@/lib/session";
import { blankToNull, useOrgAction, useOrgChange, useOrgQuery } from "@/lib/use-org";
import { ScheduleDialog } from "./schedule-dialog";

export default function SchedulesPage() {
  return (
    <RequirePermission permission="employees.read">
      <Schedules />
    </RequirePermission>
  );
}

function Schedules() {
  const { can } = useSession();
  const canManage = can("structure.manage");
  const schedules = useOrgQuery<Schedule[]>("/schedules");
  const makeDefault = useOrgAction();
  const [editing, setEditing] = useState<Schedule | "new" | null>(null);

  return (
    <>
      <PageHeader
        title="Schedules"
        description="Working hours in each employee's local time. By default, activity is recorded only in these hours."
        action={canManage && <Button onClick={() => setEditing("new")}>Add schedule</Button>}
      />
      <LoadState query={schedules}>
        {(rows) => (
          <Panel>
            <ul className="divide-y divide-line">
              {rows.map((s) => (
                <li
                  key={s.id}
                  className="flex flex-wrap items-start justify-between gap-4 px-5 py-4"
                >
                  <div>
                    <h2 className="flex items-center gap-2 font-semibold">
                      {s.name}
                      {s.is_default && <Badge tone="brand">Default</Badge>}
                    </h2>
                    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-6 gap-y-0.5 text-sm tabular-nums">
                      {s.days.map((d) => (
                        <div key={d.weekday} className="contents">
                          <dt className="text-muted">{WEEKDAYS[d.weekday]}</dt>
                          <dd>{describeHours(d)}</dd>
                        </div>
                      ))}
                    </dl>
                    <p className="mt-2 text-sm text-muted">Late after {s.grace_minutes} minutes</p>
                  </div>
                  {canManage && (
                    <span className="flex flex-wrap gap-2">
                      {!s.is_default && (
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={makeDefault.isPending}
                          aria-label={`Make ${s.name} the default`}
                          onClick={() =>
                            makeDefault.mutate({
                              method: "PATCH",
                              path: `/schedules/${s.id}`,
                              body: { is_default: true },
                              message: `${s.name} is the default now`,
                            })
                          }
                        >
                          Make default
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="secondary"
                        aria-label={`Edit ${s.name}`}
                        onClick={() => setEditing(s)}
                      >
                        Edit
                      </Button>
                      {!s.is_default && (
                        <DeleteButton
                          path={`/schedules/${s.id}`}
                          label={`Delete ${s.name}`}
                          message={`${s.name} deleted`}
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
      <Holidays canManage={canManage} />
      {editing && (
        <ScheduleDialog
          schedule={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}

function Holidays({ canManage }: { canManage: boolean }) {
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [adding, setAdding] = useState(false);
  const holidays = useOrgQuery<Holiday[]>("/holidays", { year });
  return (
    <section className="mt-10" aria-label="Holidays">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold tabular-nums">Holidays in {year}</h2>
          <Button
            size="sm"
            variant="ghost"
            aria-label="Previous year"
            onClick={() => setYear(year - 1)}
          >
            <ChevronLeft aria-hidden />
          </Button>
          <Button
            size="sm"
            variant="ghost"
            aria-label="Next year"
            onClick={() => setYear(year + 1)}
          >
            <ChevronRight aria-hidden />
          </Button>
        </div>
        {canManage && (
          <Button variant="secondary" onClick={() => setAdding(true)}>
            Add holiday
          </Button>
        )}
      </div>
      <LoadState query={holidays}>
        {(rows) => (
          <Panel>
            {rows.length === 0 ? (
              <Empty>There are no holidays in {year}.</Empty>
            ) : (
              <ul className="divide-y divide-line">
                {rows.map((h) => (
                  <li key={h.id} className="flex items-center justify-between gap-4 px-5 py-3">
                    <div>
                      <p className="font-medium">{h.name}</p>
                      <p className="text-sm tabular-nums text-muted">
                        {formatDay(h.day)}
                        {h.location_name && `, ${h.location_name} only`}
                      </p>
                    </div>
                    {canManage && (
                      <DeleteButton
                        path={`/holidays/${h.id}`}
                        label={`Delete ${h.name}`}
                        message={`${h.name} deleted`}
                      />
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        )}
      </LoadState>
      {adding && (
        <HolidayDialog
          year={year}
          onClose={(savedYear) => {
            setAdding(false);
            if (savedYear) setYear(savedYear);
          }}
        />
      )}
    </section>
  );
}

const holidaySchema = z.object({
  name: z.string().trim().min(1, "Enter a name").max(80),
  day: z.string().min(1, "Choose a date"),
  location_id: z.string(),
});

function HolidayDialog(props: { year: number; onClose: (savedYear?: number) => void }) {
  const locations = useOrgQuery<Location[]>("/locations");
  const change = useOrgChange();
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title="Add holiday"
      description="Employees see upcoming holidays on their own page."
    >
      <ApiForm
        schema={holidaySchema}
        defaults={{ name: "", day: "", location_id: "" }}
        submitLabel="Add holiday"
        onSubmit={async (values) => {
          await change(
            { method: "POST", path: "/holidays", body: blankToNull(values) },
            "Holiday added",
          );
          props.onClose(Number(values.day.slice(0, 4)));
        }}
      >
        {(form, error) => (
          <>
            <TextField label="Name" error={error("name")} {...form.register("name")} />
            <TextField label="Date" type="date" error={error("day")} {...form.register("day")} />
            <SelectField label="Location" {...form.register("location_id")}>
              <option value="">Every location</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </SelectField>
          </>
        )}
      </ApiForm>
    </Dialog>
  );
}
