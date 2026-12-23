"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { TextField } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { api, setAccessToken } from "@/lib/api";
import { useSecondFactor } from "./second-factor";

export function DeleteAccount() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const needsCode = Boolean(useSecondFactor().data?.enabled_at);
  const schema = z.object({
    password: z.string().min(1, "Enter your password"),
    code: needsCode ? z.string().trim().min(6, "Enter the code") : z.string(),
  });
  return (
    <Panel className="p-6">
      <h2 className="mb-2 text-lg font-semibold tracking-tight">Delete your account</h2>
      <p className="mb-5 text-muted">
        You can no longer sign in anywhere. What an organization recorded about your work stays with
        that organization, so ask its privacy contact about it.
      </p>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        Delete account…
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Delete your account"
        description="This happens at once and cannot be taken back."
      >
        <ApiForm
          schema={schema}
          defaults={{ password: "", code: "" }}
          submitLabel="Delete account"
          submitVariant="danger"
          onSubmit={async ({ password, code }) => {
            await api("/auth/delete-account", {
              method: "POST",
              body: needsCode ? { password, code } : { password },
            });
            setAccessToken(null);
            queryClient.clear();
            toast.success("Your account is deleted");
            router.replace("/login");
          }}
        >
          {(form, error) => (
            <>
              <TextField
                label="Your password"
                type="password"
                autoComplete="current-password"
                error={error("password")}
                {...form.register("password")}
              />
              {needsCode && (
                <TextField
                  label="Code"
                  autoComplete="one-time-code"
                  hint="From your app, or a recovery code."
                  error={error("code")}
                  {...form.register("code")}
                />
              )}
            </>
          )}
        </ApiForm>
      </Dialog>
    </Panel>
  );
}
