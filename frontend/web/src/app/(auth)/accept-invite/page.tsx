"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api, type Schemas } from "@/lib/api";
import { newPassword } from "@/lib/password";
import { useLinkToken } from "@/lib/use-link-token";

const schema = z.object({ password: newPassword });

export default function AcceptInvitePage() {
  const token = useLinkToken();
  const invitation = useQuery({
    queryKey: ["invitation", token],
    queryFn: () =>
      api<Schemas["InvitationPreview"]>("/invitations/preview", {
        method: "POST",
        body: { token },
      }),
    enabled: Boolean(token),
    // Accepting spends the token, so a later reload would report it as invalid.
    refetchOnWindowFocus: false,
  });
  const accept = useMutation({
    mutationFn: (password?: string) =>
      api("/invitations/accept", { method: "POST", body: { token, password } }),
  });

  if (accept.isSuccess) {
    return (
      <div className="grid justify-items-start gap-5">
        <h1 className="text-2xl font-semibold tracking-tight">You have joined</h1>
        <Notice tone="good">Sign in with {invitation.data?.email} to see your page.</Notice>
        <Button asChild>
          <Link href="/login">Sign in</Link>
        </Button>
      </div>
    );
  }
  if (token === null || invitation.isError) {
    return (
      <>
        <h1 className="mb-4 text-2xl font-semibold tracking-tight">Invitation</h1>
        <Notice tone="danger">
          {invitation.error?.message ?? "This link is incomplete."} Ask your administrator for a new
          one.
        </Notice>
      </>
    );
  }
  if (!invitation.data) return <p role="status">Loading…</p>;

  const { organization_name, full_name, email, has_account } = invitation.data;
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Join {organization_name}</h1>
      <p className="mb-6 mt-3 text-muted">
        Hello {full_name}. This invitation is for{" "}
        <strong className="break-all text-ink">{email}</strong>.
      </p>
      {has_account ? (
        <div className="grid justify-items-start gap-5">
          {accept.isError && <Notice tone="danger">{accept.error.message}</Notice>}
          <p>You already have an account. Your password stays the same.</p>
          <Button disabled={accept.isPending} onClick={() => accept.mutate(undefined)}>
            Join organization
          </Button>
        </div>
      ) : (
        <ApiForm
          schema={schema}
          defaults={{ password: "" }}
          submitLabel="Join organization"
          onSubmit={async (values) => {
            await accept.mutateAsync(values.password);
          }}
        >
          {(form, error) => (
            <TextField
              label="Choose a password"
              type="password"
              autoComplete="new-password"
              hint="At least 12 characters. A few unrelated words work well."
              error={error("password")}
              {...form.register("password")}
            />
          )}
        </ApiForm>
      )}
    </>
  );
}
