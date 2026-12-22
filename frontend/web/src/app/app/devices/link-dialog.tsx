"use client";

import { useMutation } from "@tanstack/react-query";

import { CopyLink } from "@/components/copy-link";
import { EmployeeSearch } from "@/components/employee-search";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { api, type Employee, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

export function LinkDialog({ onClose }: { onClose: () => void }) {
  const orgId = useSession().org.organization_id;
  const create = useMutation({
    mutationFn: (employee: Employee) =>
      api<Schemas["EnrollmentOut"]>("/devices/enrollments", {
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
      title="Link a computer"
      description="The employee reads what will be recorded and has to agree before it starts."
    >
      <div className="grid gap-5">
        {create.isError && <Notice tone="danger">{create.error.message}</Notice>}
        {create.isPending && <p role="status">Creating the link…</p>}
        {create.data && employee ? (
          <>
            <p>
              Send this link to <strong>{employee.full_name}</strong>, or paste it into the
              WorkPulse agent on their computer. It works once, until{" "}
              {formatDateTime(create.data.expires_at)}.
            </p>
            <CopyLink label="Link for the agent" link={create.data.link} />
            <p className="text-sm text-muted">
              This is the only time it is shown. A new link replaces this one.
            </p>
          </>
        ) : (
          !create.isPending && (
            <EmployeeSearch label="Who works on this computer?" onPick={create.mutate} />
          )
        )}
      </div>
    </Dialog>
  );
}
