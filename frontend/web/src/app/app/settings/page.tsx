"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { RequirePermission } from "@/components/require-permission";
import { Notice } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type OrgSettings } from "@/lib/api";
import { WEEKDAYS } from "@/lib/format";
import { timeZones } from "@/lib/time-zones";
import { useSession } from "@/lib/session";
import { Deletion } from "./deletion";
import { describeKept, Retention } from "./retention";

const profile = z.object({ name: z.string().trim().min(2, "Enter a name").max(120) });
const preferences = z.object({
  timezone: z.string(),
  week_start: z.string(),
  privacy_contact_email: z.union([z.literal(""), z.email("Enter a valid email address")]),
});

export default function SettingsPage() {
  return (
    <RequirePermission permission="organization.read">
      <Settings />
    </RequirePermission>
  );
}

function Settings() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const queryClient = useQueryClient();
  const settings = useQuery({
    queryKey: [orgId, "settings"],
    queryFn: () => api<OrgSettings>(`/organizations/${orgId}/settings`),
  });

  if (settings.isError) return <Notice tone="danger">{settings.error.message}</Notice>;
  if (!settings.data) return <p role="status">Loading…</p>;
  const current = settings.data;

  if (!can("organization.update")) {
    return (
      <>
        <PageHeader title="Organization" />
        <Panel className="p-5">
          <dl className="grid gap-4 sm:grid-cols-2">
            <Fact label="Name" value={org.organization_name} />
            <Fact label="Time zone" value={current.timezone} />
            <Fact label="Week starts on" value={WEEKDAYS[current.week_start]} />
            <Fact label="Privacy contact" value={current.privacy_contact_email ?? "Not set"} />
            <Fact label="Activity is kept for" value={describeKept(current.activity_keep_days)} />
            <Fact
              label="Attendance is kept for"
              value={describeKept(current.attendance_keep_days)}
            />
          </dl>
        </Panel>
      </>
    );
  }

  const zones = timeZones(current.timezone);
  return (
    <>
      <PageHeader title="Organization" />
      <div className="grid max-w-2xl gap-6">
        <Panel className="p-6">
          <ApiForm
            schema={profile}
            defaults={{ name: org.organization_name }}
            submitLabel="Save name"
            onSubmit={async (values) => {
              await api(`/organizations/${orgId}`, { method: "PATCH", body: values });
              await queryClient.invalidateQueries({ queryKey: ["me"] });
              toast.success("Name saved");
            }}
          >
            {(form, error) => (
              <TextField
                label="Organization name"
                error={error("name")}
                {...form.register("name")}
              />
            )}
          </ApiForm>
        </Panel>
        <Panel className="p-6">
          <ApiForm
            schema={preferences}
            defaults={{
              timezone: current.timezone,
              week_start: String(current.week_start),
              privacy_contact_email: current.privacy_contact_email ?? "",
            }}
            submitLabel="Save settings"
            onSubmit={async (values) => {
              await api(`/organizations/${orgId}/settings`, {
                method: "PATCH",
                body: {
                  timezone: values.timezone,
                  week_start: Number(values.week_start),
                  privacy_contact_email: values.privacy_contact_email || null,
                },
              });
              await queryClient.invalidateQueries({ queryKey: [orgId] });
              toast.success("Settings saved");
            }}
          >
            {(form, error) => (
              <>
                <SelectField
                  label="Time zone"
                  hint="Days and reports use this time zone."
                  error={error("timezone")}
                  {...form.register("timezone")}
                >
                  {zones.map((zone) => (
                    <option key={zone}>{zone}</option>
                  ))}
                </SelectField>
                <SelectField
                  label="Week starts on"
                  error={error("week_start")}
                  {...form.register("week_start")}
                >
                  {WEEKDAYS.map((day, index) => (
                    <option key={day} value={index}>
                      {day}
                    </option>
                  ))}
                </SelectField>
                <TextField
                  label="Privacy contact"
                  type="email"
                  hint="Employees see this address when they have questions about monitoring."
                  error={error("privacy_contact_email")}
                  {...form.register("privacy_contact_email")}
                />
              </>
            )}
          </ApiForm>
        </Panel>
        <Retention settings={current} />
        {org.role_key === "owner" && <Deletion />}
      </div>
    </>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}
