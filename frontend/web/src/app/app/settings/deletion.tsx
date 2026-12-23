"use client";

import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import type { Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useOrgAction, useOrgChange, useOrgQuery } from "@/lib/use-org";

const schema = z.object({
  name: z.string().trim().min(1, "Enter the name"),
  password: z.string().min(1, "Enter your password"),
});

/** Only owners see it. The server deletes the organization after 14 days unless an owner stops it. */
export function Deletion() {
  const { org } = useSession();
  const [open, setOpen] = useState(false);
  const change = useOrgChange();
  const action = useOrgAction();
  const base = `/organizations/${org.organization_id}`;
  const organization = useOrgQuery<Schemas["OrganizationOut"]>(base);
  return (
    <Panel className="p-6" aria-label="Delete the organization">
      <h2 className="mb-2 text-lg font-semibold tracking-tight">Delete the organization</h2>
      <LoadState query={organization}>
        {({ delete_at }) =>
          delete_at ? (
            <div className="grid justify-items-start gap-5">
              <Notice tone="danger">
                This organization will be deleted on {formatDateTime(delete_at)}, with everything in
                it. Until then everything goes on as usual.
              </Notice>
              <Button
                disabled={action.isPending}
                onClick={() =>
                  action.mutate({
                    method: "DELETE",
                    path: `${base}/deletion`,
                    message: "The organization stays",
                  })
                }
              >
                Keep the organization
              </Button>
            </div>
          ) : (
            <>
              <p className="mb-5 text-muted">
                All employees, activity, screenshots, reports and settings are deleted after 14 days
                and cannot be brought back. Accounts stay, because people can be in other
                organizations too.
              </p>
              <Button variant="secondary" onClick={() => setOpen(true)}>
                Delete organization…
              </Button>
            </>
          )
        }
      </LoadState>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={`Delete ${org.organization_name}`}
        description="You have 14 days to change your mind. Every owner gets an email about it."
      >
        <ApiForm
          schema={schema}
          defaults={{ name: "", password: "" }}
          submitLabel="Delete after 14 days"
          submitVariant="danger"
          onSubmit={async (values) => {
            await change(
              { method: "POST", path: `${base}/deletion`, body: values },
              "The organization will be deleted in 14 days",
            );
            setOpen(false);
          }}
        >
          {(form, error) => (
            <>
              <TextField
                label="Name of the organization"
                autoComplete="off"
                hint={`Enter ${org.organization_name} to confirm.`}
                error={error("name")}
                {...form.register("name")}
              />
              <TextField
                label="Your password"
                type="password"
                autoComplete="current-password"
                error={error("password")}
                {...form.register("password")}
              />
            </>
          )}
        </ApiForm>
      </Dialog>
    </Panel>
  );
}
