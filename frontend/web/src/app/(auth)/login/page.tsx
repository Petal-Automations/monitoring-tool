"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { TextField } from "@/components/ui/field";
import { api, setAccessToken, type Schemas } from "@/lib/api";

const schema = z.object({
  email: z.email("Enter your work email address"),
  password: z.string().min(1, "Enter your password"),
});

export default function LoginPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold tracking-tight">Sign in</h1>
      <ApiForm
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
          const token = await api<Schemas["AccessTokenOut"]>("/auth/login", {
            method: "POST",
            body: values,
          });
          setAccessToken(token.access_token);
          queryClient.clear();
          router.replace("/app");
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
