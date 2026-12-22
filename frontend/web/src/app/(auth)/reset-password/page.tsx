"use client";

import Link from "next/link";
import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api } from "@/lib/api";
import { newPassword } from "@/lib/password";
import { useLinkToken } from "@/lib/use-link-token";

const schema = z.object({ password: newPassword });

export default function ResetPasswordPage() {
  const token = useLinkToken();
  const [done, setDone] = useState(false);
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold tracking-tight">Choose a new password</h1>
      {done ? (
        <div className="grid justify-items-start gap-5">
          <Notice tone="good">Your password is changed. Other sessions are signed out.</Notice>
          <Button asChild>
            <Link href="/login">Sign in</Link>
          </Button>
        </div>
      ) : token === null ? (
        <p className="text-muted">
          This link is incomplete.{" "}
          <Link href="/forgot-password" className="text-brand underline">
            Ask for a new one
          </Link>
          .
        </p>
      ) : (
        <ApiForm
          schema={schema}
          defaults={{ password: "" }}
          submitLabel="Change password"
          onSubmit={async (values) => {
            await api("/auth/reset-password", { method: "POST", body: { ...values, token } });
            setDone(true);
          }}
        >
          {(form, error) => (
            <TextField
              label="New password"
              type="password"
              autoComplete="new-password"
              hint="At least 12 characters."
              error={error("password")}
              {...form.register("password")}
            />
          )}
        </ApiForm>
      )}
    </>
  );
}
