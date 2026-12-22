"use client";

import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import type { Employee } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useOrgAction, useOrgChange } from "@/lib/use-org";

const schema = z.object({ full_name: z.string().trim().min(1, "Enter the name") });

/** Deletes a former employee with everything that was recorded, after 7 days. */
export function Erasure({ employee, onDone }: { employee: Employee; onDone: () => void }) {
  const [asking, setAsking] = useState(false);
  const change = useOrgChange();
  const action = useOrgAction(onDone);
  const path = `/employees/${employee.id}/erasure`;

  if (employee.erase_at) {
    return (
      <div className="grid justify-items-start gap-3">
        <Notice tone="danger">
          Everything about {employee.full_name} will be deleted on{" "}
          {formatDateTime(employee.erase_at)}.
        </Notice>
        <Button
          variant="secondary"
          disabled={action.isPending}
          onClick={() => action.mutate({ method: "DELETE", path, message: "The records stay" })}
        >
          Keep the records
        </Button>
      </div>
    );
  }
  if (!asking) {
    return (
      <Button variant="secondary" className="justify-self-start" onClick={() => setAsking(true)}>
        Delete all records…
      </Button>
    );
  }
  return (
    <div className="grid gap-4">
      <p>
        After 7 days, the activity, attendance, screenshots and computers of {employee.full_name}{" "}
        are deleted, and the employee too. They cannot be brought back. Reports that were made
        before expire by themselves within 7 days.
      </p>
      <ApiForm
        schema={schema}
        defaults={{ full_name: "" }}
        submitLabel="Delete after 7 days"
        submitVariant="danger"
        onSubmit={async (values) => {
          await change(
            { method: "POST", path, body: values },
            "The records will be deleted in 7 days",
          );
          onDone();
        }}
      >
        {(form, error) => (
          <TextField
            label="Name of the employee"
            autoComplete="off"
            hint={`Enter ${employee.full_name} to confirm.`}
            error={error("full_name")}
            {...form.register("full_name")}
          />
        )}
      </ApiForm>
    </div>
  );
}
