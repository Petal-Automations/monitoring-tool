"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { DayField } from "@/components/day-field";
import { DayView } from "@/components/day-view";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import { api, type AttendanceDay, type Timeline } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { toInstant, toLocal, today } from "@/lib/time";
import { useOrgChange, useOrgQuery } from "@/lib/use-org";

export default function EmployeeDayPage() {
  return (
    <RequirePermission permission="attendance.read">
      <Suspense>
        <EmployeeDay />
      </Suspense>
    </RequirePermission>
  );
}

function EmployeeDay() {
  const { org, can } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const employee = params.get("employee") ?? "";
  const day = params.get("day") ?? today();
  const [correcting, setCorrecting] = useState(false);
  const attendance = useOrgQuery<AttendanceDay[]>(`/attendance/${employee}`, {
    first_day: day,
    last_day: day,
  });
  const timeline = useQuery({
    queryKey: [org.organization_id, "timeline", employee, day],
    queryFn: () =>
      api<Timeline>("/activity/timeline", {
        orgId: org.organization_id,
        query: { employee_id: employee, day },
      }),
    enabled: can("activity.read"),
  });

  return (
    <LoadState query={attendance}>
      {([entry]) => (
        <>
          <PageHeader
            title={entry.employee_name}
            description={formatDay(day)}
            action={
              <div className="flex flex-wrap items-end gap-3">
                <DayField
                  label="Day"
                  value={day}
                  onChange={(value) =>
                    router.replace(`/app/attendance/day?employee=${employee}&day=${value}`)
                  }
                />
                {can("employees.read") && (
                  <Button variant="secondary" asChild>
                    <Link href={`/app/employees/details?employee=${employee}`}>Employee</Link>
                  </Button>
                )}
                {can("screenshots.read") && (
                  <Button variant="secondary" asChild>
                    <Link href={`/app/screenshots?employee=${employee}&day=${day}`}>
                      Screenshots
                    </Link>
                  </Button>
                )}
                {can("attendance.manage") && (
                  <Button variant="secondary" onClick={() => setCorrecting(true)}>
                    Correct…
                  </Button>
                )}
              </div>
            }
          />
          {timeline.isError && <Notice tone="danger">{timeline.error.message}</Notice>}
          <DayView entry={entry} timeline={timeline.data} />
          {correcting && <CorrectDialog entry={entry} onClose={() => setCorrecting(false)} />}
        </>
      )}
    </LoadState>
  );
}

const schema = z.object({
  first_in: z.string().min(1, "Enter a time"),
  last_out: z.string().min(1, "Enter a time"),
  reason: z.string().trim().min(3, "Say why, so that others can follow it").max(300),
});

function CorrectDialog({ entry, onClose }: { entry: AttendanceDay; onClose: () => void }) {
  const change = useOrgChange();
  const zone = entry.timezone;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Correct ${formatDay(entry.day)}`}
      description={`Times are in ${zone}. The recorded activity stays as it is, and the employee sees the reason.`}
    >
      <ApiForm
        schema={schema}
        defaults={{
          first_in: entry.first_in ? toLocal(entry.first_in, zone) : `${entry.day}T09:00`,
          last_out: entry.last_out ? toLocal(entry.last_out, zone) : `${entry.day}T18:00`,
          reason: "",
        }}
        submitLabel="Save correction"
        onSubmit={async (values) => {
          await change(
            {
              method: "POST",
              path: "/attendance/adjustments",
              body: {
                employee_id: entry.employee_id,
                day: entry.day,
                first_in: toInstant(values.first_in, zone),
                last_out: toInstant(values.last_out, zone),
                reason: values.reason,
              },
            },
            "Attendance corrected",
          );
          onClose();
        }}
      >
        {(form, error) => (
          <>
            <TextField
              label="Came"
              type="datetime-local"
              error={error("first_in")}
              {...form.register("first_in")}
            />
            <TextField
              label="Left"
              type="datetime-local"
              error={error("last_out")}
              {...form.register("last_out")}
            />
            <TextField
              label="Reason"
              maxLength={300}
              error={error("reason")}
              {...form.register("reason")}
            />
          </>
        )}
      </ApiForm>
    </Dialog>
  );
}
