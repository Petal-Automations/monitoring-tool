"use client";

import Link from "next/link";
import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { TextField } from "@/components/ui/field";
import { api } from "@/lib/api";
import { newPassword } from "@/lib/password";

const schema = z.object({
  organization_name: z.string().trim().min(2, "Enter your organization's name").max(120),
  full_name: z.string().trim().min(2, "Enter your name").max(120),
  email: z.email("Enter your work email address"),
  password: newPassword,
});

export default function RegisterPage() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  if (sentTo) {
    return (
      <div role="status">
        <h1 className="text-2xl font-semibold tracking-tight">Check your inbox</h1>
        <p className="mt-3 text-muted">
          We sent a link to <strong className="break-all text-ink">{sentTo}</strong>. Open it to
          verify your address, then sign in.
        </p>
        <p className="mt-5 text-sm">
          <Link href="/verify-email" className="text-brand underline">
            Send the link again
          </Link>
        </p>
      </div>
    );
  }
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold tracking-tight">Create your organization</h1>
      <ApiForm
        schema={schema}
        defaults={{ organization_name: "", full_name: "", email: "", password: "" }}
        submitLabel="Create organization"
        onSubmit={async (values) => {
          const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
          await api("/auth/register", { method: "POST", body: { ...values, timezone } });
          setSentTo(values.email);
        }}
      >
        {(form, error) => (
          <>
            <TextField
              label="Organization name"
              autoComplete="organization"
              error={error("organization_name")}
              {...form.register("organization_name")}
            />
            <TextField
              label="Your name"
              autoComplete="name"
              error={error("full_name")}
              {...form.register("full_name")}
            />
            <TextField
              label="Work email"
              type="email"
              autoComplete="email"
              error={error("email")}
              {...form.register("email")}
            />
            <TextField
              label="Password"
              type="password"
              autoComplete="new-password"
              hint="At least 12 characters. A few unrelated words work well."
              error={error("password")}
              {...form.register("password")}
            />
          </>
        )}
      </ApiForm>
      <p className="mt-6 text-sm text-muted">
        Already registered?{" "}
        <Link href="/login" className="text-brand underline">
          Sign in
        </Link>
      </p>
    </>
  );
}
