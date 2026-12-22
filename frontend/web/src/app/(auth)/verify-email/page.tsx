"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";

import { EmailRequest } from "@/components/email-request";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { api, type Schemas } from "@/lib/api";
import { useLinkToken } from "@/lib/use-link-token";

export default function VerifyEmailPage() {
  const token = useLinkToken();
  const verify = useMutation({
    mutationFn: () =>
      api<Schemas["MessageOut"]>("/auth/verify-email", { method: "POST", body: { token } }),
  });

  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold tracking-tight">Verify your email</h1>
      {verify.isSuccess ? (
        <div className="grid justify-items-start gap-5">
          <Notice tone="good">{verify.data.message}</Notice>
          <Button asChild>
            <Link href="/login">Sign in</Link>
          </Button>
        </div>
      ) : token && !verify.isError ? (
        // A click is needed because mail scanners open links, and the token works only once.
        <Button onClick={() => verify.mutate()} disabled={verify.isPending}>
          {verify.isPending ? "Please wait…" : "Verify my email address"}
        </Button>
      ) : token !== undefined ? (
        <div className="grid gap-5">
          {verify.isError && <Notice tone="danger">{verify.error.message}</Notice>}
          <p className="text-muted">Enter your address and we will send you a new link.</p>
          <EmailRequest path="/auth/resend-verification" submitLabel="Send link" />
        </div>
      ) : null}
    </>
  );
}
