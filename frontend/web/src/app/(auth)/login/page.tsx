"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { TextField } from "@/components/ui/field";
import { Button } from "@/components/ui/button";
import { api, ApiError, setAccessToken, type Schemas } from "@/lib/api";

const schema = z.object({
  email: z.email("Enter your work email address"),
  password: z.string().min(1, "Enter your password"),
});

const codeSchema = z.object({ code: z.string().trim().min(6, "Enter the code") });

type Credentials = z.infer<typeof schema>;

export default function LoginPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  // Kept only while the page waits for the code.
  const [credentials, setCredentials] = useState<Credentials | null>(null);

  async function signIn(values: Credentials & { code?: string }) {
    const token = await api<Schemas["AccessTokenOut"]>("/auth/login", {
      method: "POST",
      body: values,
    });
    setAccessToken(token.access_token);
    queryClient.clear();
    router.replace("/app");
  }

  if (credentials) {
    return (
      <>
        <h1 className="mb-2 text-2xl font-semibold tracking-tight">Enter your code</h1>
        <p className="mb-6 text-muted">
          Open your authenticator app and enter the 6 digits for WorkPulse AI. Without your phone,
          enter one of your recovery codes.
        </p>
        <ApiForm
          key="code"
          schema={codeSchema}
          defaults={{ code: "" }}
          submitLabel="Sign in"
          onSubmit={({ code }) => signIn({ ...credentials, code })}
        >
          {(form, error) => (
            <TextField
              label="Code"
              autoComplete="one-time-code"
              autoFocus
              error={error("code")}
              {...form.register("code")}
            />
          )}
        </ApiForm>
        <Button className="mt-6" size="sm" variant="ghost" onClick={() => setCredentials(null)}>
          Use another account
        </Button>
      </>
    );
  }

  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold tracking-tight">Sign in</h1>
      <ApiForm
        key="password"
        schema={schema}
        defaults={{ email: "", password: "" }}
        submitLabel="Sign in"
        onError={(error) =>
          error.code === "email_not_verified" ? (
            <>
              Verify your email address first.{" "}
              <Link href="/verify-email" className="font-medium underline">
                Send a new link
              </Link>
            </>
          ) : null
        }
        onSubmit={async (values) => {
          try {
            await signIn(values);
          } catch (error) {
            if (!(error instanceof ApiError) || error.code !== "second_factor_needed") throw error;
            setCredentials(values);
          }
        }}
      >
        {(form, error) => (
          <>
            <TextField
              label="Email"
              type="email"
              autoComplete="username"
              error={error("email")}
              {...form.register("email")}
            />
            <TextField
              label="Password"
              type="password"
              autoComplete="current-password"
              error={error("password")}
              {...form.register("password")}
            />
          </>
        )}
      </ApiForm>
      <p className="mt-6 flex flex-wrap justify-between gap-3 text-sm">
        <Link href="/forgot-password" className="text-brand underline">
          Forgot your password?
        </Link>
        <Link href="/register" className="text-brand underline">
          Create an organization
        </Link>
      </p>
    </>
  );
}
