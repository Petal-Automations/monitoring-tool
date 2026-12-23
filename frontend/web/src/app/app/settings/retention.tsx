"use client";

import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { TextField } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { api, type OrgSettings } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

const days = z
  .string()
  .trim()
  .refine((value) => value === "" || (/^\d+$/.test(value) && +value >= 30 && +value <= 3650), {
    message: "Enter 30 to 3650 days, or leave it empty",
  });
const schema = z.object({ activity_keep_days: days, attendance_keep_days: days });

const shown = (value: number | null) => (value === null ? "" : String(value));
const sent = (value: string) => (value === "" ? null : Number(value));

export function describeKept(value: number | null) {
  return value === null ? "Not deleted by age" : `${value} days`;
}

/** How long the organization keeps what the computers recorded. A job deletes it every hour. */
export function Retention({ settings }: { settings: OrgSettings }) {
  const orgId = useSession().org.organization_id;
  const queryClient = useQueryClient();
  const waiting = settings.delete_from !== null && new Date(settings.delete_from) > new Date();
  return (
    <Panel className="p-6" aria-label="How long data is kept">
      <h2 className="mb-2 text-lg font-semibold tracking-tight">How long data is kept</h2>
      <p className="mb-5 text-muted">
        Older data is deleted automatically and cannot be brought back. Empty means that nothing is
        deleted because of its age. Each monitoring policy has its own time for screenshots.
      </p>
      <ApiForm
        schema={schema}
        defaults={{
          activity_keep_days: shown(settings.activity_keep_days),
          attendance_keep_days: shown(settings.attendance_keep_days),
        }}
        submitLabel="Save times"
        onSubmit={async (values) => {
          await api(`/organizations/${orgId}/settings`, {
            method: "PATCH",
            body: {
              activity_keep_days: sent(values.activity_keep_days),
              attendance_keep_days: sent(values.attendance_keep_days),
            },
          });
          await queryClient.invalidateQueries({ queryKey: [orgId] });
          toast.success("Times saved");
        }}
      >
        {(form, error) => (
          <>
            <TextField
              label="Activity, applications and websites (days)"
              inputMode="numeric"
              error={error("activity_keep_days")}
              {...form.register("activity_keep_days")}
            />
            <TextField
              label="Attendance and leave (days)"
              inputMode="numeric"
              hint="At least as long as the activity. Your law can ask for a minimum time."
              error={error("attendance_keep_days")}
              {...form.register("attendance_keep_days")}
            />
          </>
        )}
      </ApiForm>
      {waiting && (
        <p className="mt-4 text-sm text-muted">
          The last change deletes nothing before {formatDateTime(settings.delete_from!)}.
        </p>
      )}
    </Panel>
  );
}
