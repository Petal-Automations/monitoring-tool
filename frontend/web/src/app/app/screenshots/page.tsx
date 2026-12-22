"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { DayField, TeamField } from "@/components/day-field";
import { EmployeeSearch } from "@/components/employee-search";
import { Gallery } from "@/components/gallery";
import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { Device, Employee, Page, ScreenshotPage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { today } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";

export default function ScreenshotsPage() {
  return (
    <RequirePermission permission="screenshots.read">
      <Suspense>
        <Screenshots />
      </Suspense>
    </RequirePermission>
  );
}

function Screenshots() {
  const { can } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const day = params.get("day") ?? today();
  const employee = params.get("employee") ?? "";
  const team = params.get("team") ?? "";
  const device = params.get("device") ?? "";
  const page = Number(params.get("page") ?? 1);
  const [view, setView] = useState("time");
  const go = (change: Record<string, string>) => {
    const next = { day, employee, team, device, page: "", ...change };
    const filled = Object.entries(next).filter(([, value]) => value);
    router.replace(`/app/screenshots?${new URLSearchParams(filled)}`);
  };
  const query = {
    first_day: day,
    last_day: day,
    page,
    page_size: 24,
    employee_id: employee,
    team_id: team,
    device_id: device,
  };
  const shots = useOrgQuery<ScreenshotPage>("/screenshots", query);
  return (
    <>
      <PageHeader
        title="Screenshots"
        description="Pictures that the monitoring policy allowed. They are deleted when their time is over."
      />
      <div className="mb-6 grid items-start gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <DayField label="Day" value={day} onChange={(value) => go({ day: value })} />
        <TeamField value={team} onChange={(value) => go({ team: value })} />
        {can("employees.read") &&
          (employee ? (
            <ChosenEmployee id={employee} onClear={() => go({ employee: "", device: "" })} />
          ) : (
            <EmployeeSearch label="Employee" onPick={(e) => go({ employee: e.id, team: "" })} />
          ))}
        {employee && can("devices.read") && (
          <DeviceField
            employee={employee}
            value={device}
            onChange={(value) => go({ device: value })}
          />
        )}
        <SelectField label="View" value={view} onChange={(event) => setView(event.target.value)}>
          <option value="time">By hour</option>
          <option value="grid">Grid</option>
        </SelectField>
      </div>
      <LoadState query={shots}>
        {(data) =>
          data.items.length === 0 ? (
            <Panel className="px-5 py-10 text-center text-muted">
              There are no pictures for this day and these filters.
            </Panel>
          ) : (
            <Gallery
              // Closed again whenever other pictures are listed.
              key={data.items[0].id + data.items.length}
              path="/screenshots"
              data={data}
              byHour={view === "time"}
              canDelete={can("screenshots.delete")}
              onPage={(value) => go({ page: String(value) })}
            />
          )
        }
      </LoadState>
    </>
  );
}

function ChosenEmployee({ id, onClear }: { id: string; onClear: () => void }) {
  const employee = useOrgQuery<Employee>(`/employees/${id}`);
  return (
    <div className="grid gap-1.5">
      <span className="text-sm font-medium">Employee</span>
      <Button variant="secondary" className="justify-between" onClick={onClear}>
        <span className="truncate">{employee.data?.full_name ?? "One employee"}</span>
        <span aria-hidden>×</span>
        <span className="sr-only">, show everyone</span>
      </Button>
    </div>
  );
}

function DeviceField(props: {
  employee: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const devices = useOrgQuery<Page<Device>>("/devices", {
    employee_id: props.employee,
    page_size: 100,
  });
  return (
    <SelectField
      label="Computer"
      value={props.value}
      onChange={(event) => props.onChange(event.target.value)}
    >
      <option value="">All computers</option>
      {devices.data?.items.map((d) => (
        <option key={d.id} value={d.id}>
          {d.name}
        </option>
      ))}
    </SelectField>
  );
}
