"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Badge, Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type SessionInfo } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { newPassword } from "@/lib/password";
import { useSession } from "@/lib/session";
import { DeleteAccount } from "./delete-account";
import { SecondFactor } from "./second-factor";

const schema = z.object({
  current_password: z.string().min(1, "Enter your current password"),
  new_password: newPassword,
});

export default function AccountPage() {
  const { user } = useSession();
  const queryClient = useQueryClient();
  const sessions = useQuery({
    queryKey: ["sessions"],
    queryFn: () => api<SessionInfo[]>("/auth/sessions"),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/auth/sessions/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Session ended");
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
    },
    onError: (error) => toast.error(error.message),
  });

  return (
    <>
      <PageHeader title="Your account" description={user.email} />
      <div className="grid max-w-2xl gap-9">
        <Panel className="p-6">
          <h2 className="mb-5 text-lg font-semibold tracking-tight">Change password</h2>
          <ApiForm
            schema={schema}
            defaults={{ current_password: "", new_password: "" }}
            submitLabel="Change password"
            onSubmit={async (values, form) => {
              await api("/auth/change-password", { method: "POST", body: values });
              form.reset();
              toast.success("Password changed. Your other sessions are signed out.");
              await queryClient.invalidateQueries({ queryKey: ["sessions"] });
            }}
          >
            {(form, error) => (
              <>
                <TextField
                  label="Current password"
                  type="password"
                  autoComplete="current-password"
                  error={error("current_password")}
                  {...form.register("current_password")}
                />
                <TextField
                  label="New password"
                  type="password"
                  autoComplete="new-password"
                  hint="At least 12 characters."
                  error={error("new_password")}
                  {...form.register("new_password")}
                />
              </>
            )}
          </ApiForm>
        </Panel>
        <SecondFactor />
        <section>
          <h2 className="mb-3 text-lg font-semibold tracking-tight">Where you are signed in</h2>
          {sessions.isError && <Notice tone="danger">{sessions.error.message}</Notice>}
          <Panel>
            <ul className="divide-y divide-line">
              {sessions.data?.map((s) => (
                <li key={s.id} className="flex items-start justify-between gap-4 px-5 py-4">
                  <div className="min-w-0">
                    <p className="[overflow-wrap:anywhere]">{s.user_agent ?? "Unknown browser"}</p>
                    <p className="mt-1 text-sm tabular-nums text-muted">
                      {s.ip_address ?? "Unknown address"}, last used{" "}
                      {formatDateTime(s.last_seen_at)}
                    </p>
                  </div>
                  {s.is_current ? (
                    <Badge tone="brand">This browser</Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={revoke.isPending}
                      onClick={() => revoke.mutate(s.id)}
                    >
                      Sign out
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </Panel>
        </section>
        <DeleteAccount />
      </div>
    </>
  );
}
