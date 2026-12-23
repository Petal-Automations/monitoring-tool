"use client";

import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";

import { CopyLink } from "@/components/copy-link";
import { EmployeeSearch } from "@/components/employee-search";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { api, apiFile, type Employee, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { saveFile } from "@/lib/save-file";
import { useSession } from "@/lib/session";

type Enrollment = Schemas["EnrollmentOut"];

export function LinkDialog({ onClose }: { onClose: () => void }) {
  const orgId = useSession().org.organization_id;
  const create = useMutation({
    mutationFn: (employee: Employee) =>
      api<Enrollment>("/devices/enrollments", {
        method: "POST",
        orgId,
        body: { employee_id: employee.id },
      }),
  });
  const employee = create.variables;

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Add a computer"
      description="Get one agent file for one employee, and run it on that person's computer."
    >
      <div className="grid gap-5">
        {create.isError && <Notice tone="danger">{create.error.message}</Notice>}
        {create.isPending && <p role="status">Preparing…</p>}
        {create.data && employee ? (
          <Ready employee={employee} enrollment={create.data} />
        ) : (
          !create.isPending && (
            <EmployeeSearch label="Who works on this computer?" onPick={create.mutate} />
          )
        )}
      </div>
    </Dialog>
  );
}

function Ready({ employee, enrollment }: { employee: Employee; enrollment: Enrollment }) {
  const { org, can } = useSession();
  const download = useMutation({
    mutationFn: () =>
      apiFile("/devices/setup-file", {
        method: "POST",
        orgId: org.organization_id,
        body: { token: enrollment.link.split("#token=")[1] },
      }),
    onSuccess: (file) => saveFile(file, `WorkPulse setup - ${employee.full_name}.exe`),
  });

  return (
    <>
      <div className="grid justify-items-start gap-3">
        <Button size="lg" disabled={download.isPending} onClick={() => download.mutate()}>
          <Download aria-hidden />
          {download.isPending ? "Preparing the file…" : `Download for ${employee.full_name}`}
        </Button>
        {download.isError && <Notice tone="danger">{download.error.message}</Notice>}
        {download.isSuccess && (
          <Notice tone="good">The agent file is in the downloads of your browser.</Notice>
        )}
        <p className="text-sm text-muted">
          For Windows 10 and 11. It works for one computer, until{" "}
          {formatDateTime(enrollment.expires_at)}. Give it only to {employee.full_name}. A new file
          for the same person replaces this one.
        </p>
      </div>
      <ol className="grid list-decimal gap-1.5 pl-5">
        <li>Copy the file to the employee&apos;s computer and open it.</li>
        <li>
          If Windows shows a blue warning, choose <strong>More info</strong>, then{" "}
          <strong>Run anyway</strong>. The file has no publisher certificate yet.
        </li>
        <li>
          Finish the setup. {employee.full_name} reads what is recorded and presses{" "}
          <strong>I understand, link this computer</strong>.
        </li>
        <li>The computer appears in this list within a minute.</li>
      </ol>
      <Recorded enrollment={enrollment} canChange={can("policies.manage")} />
      <details>
        <summary className="cursor-pointer text-sm font-medium">
          The agent is already on that computer
        </summary>
        <div className="mt-3 grid gap-3">
          <p className="text-sm text-muted">
            Open WorkPulse there, choose “Link this computer” and paste this link. It is for the
            same one computer as the file.
          </p>
          <CopyLink label="Link for the agent" link={enrollment.link} />
        </div>
      </details>
    </>
  );
}

function Recorded({ enrollment, canChange }: { enrollment: Enrollment; canChange: boolean }) {
  const policies = canChange ? (
    <Link href="/app/policies" className="font-medium underline">
      Monitoring
    </Link>
  ) : (
    "Monitoring"
  );
  if (!enrollment.records_activity) {
    return (
      <Notice tone="danger">
        This person&apos;s policy records only when the computer and the agent start and stop. To
        see activity, programs, websites or screenshots, turn them on in {policies}.
      </Notice>
    );
  }
  return (
    <details>
      <summary className="cursor-pointer text-sm font-medium">What will be recorded</summary>
      <ul className="mt-2 grid list-disc gap-1 pl-5 text-sm text-muted">
        {enrollment.data_collected.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {enrollment.only_scheduled_hours && (
        <p className="mt-2 text-sm">
          Activity is recorded only during this person&apos;s working hours. Change that in{" "}
          {policies}.
        </p>
      )}
    </details>
  );
}
