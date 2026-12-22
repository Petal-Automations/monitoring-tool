"use client";

import { useState } from "react";
import { z } from "zod";

import { api, type Schemas } from "@/lib/api";
import { ApiForm } from "./auth-form";
import { Notice } from "./ui/feedback";
import { TextField } from "./ui/field";

const schema = z.object({ email: z.email("Enter your work email address") });

export function EmailRequest({ path, submitLabel }: { path: string; submitLabel: string }) {
  const [message, setMessage] = useState<string | null>(null);
  if (message) return <Notice tone="good">{message}</Notice>;
  return (
    <ApiForm
      schema={schema}
      defaults={{ email: "" }}
      submitLabel={submitLabel}
      onSubmit={async (values) => {
        const result = await api<Schemas["MessageOut"]>(path, { method: "POST", body: values });
        setMessage(result.message);
      }}
    >
      {(form, error) => (
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          error={error("email")}
          {...form.register("email")}
        />
      )}
    </ApiForm>
  );
}
