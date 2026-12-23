"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState, type ReactNode } from "react";
import {
  useForm,
  type DefaultValues,
  type FieldValues,
  type Path,
  type UseFormReturn,
} from "react-hook-form";
import type { z } from "zod";

import { ApiError } from "@/lib/api";
import { Button } from "./ui/button";
import { Notice } from "./ui/feedback";

type Props<T extends FieldValues> = {
  schema: z.ZodType<T, T>;
  defaults: DefaultValues<T>;
  submitLabel: string;
  submitVariant?: "primary" | "danger";
  onSubmit: (values: T, form: UseFormReturn<T>) => Promise<void>;
  children: (form: UseFormReturn<T>, error: (name: Path<T>) => string | undefined) => ReactNode;
  onError?: (error: ApiError) => ReactNode;
};

/** Form with client validation, server field errors and a disabled state while it submits. */
export function ApiForm<T extends FieldValues>(props: Props<T>) {
  const [failure, setFailure] = useState<ReactNode>(null);
  const form = useForm<T>({
    resolver: zodResolver(props.schema),
    defaultValues: props.defaults,
  });

  async function submit(values: T) {
    setFailure(null);
    try {
      await props.onSubmit(values, form);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      let shown = false;
      for (const [field, message] of Object.entries(error.fields)) {
        if (field in values) {
          form.setError(field as Path<T>, { message });
          shown = true;
        }
      }
      const detail = Object.values(error.fields).join(". ");
      if (!shown) setFailure(props.onError?.(error) ?? (detail || error.message));
    }
  }

  return (
    // Sent before the page is ready, a form without a method would put a password into the address.
    <form method="post" noValidate onSubmit={form.handleSubmit(submit)} className="grid gap-5">
      {failure && <Notice tone="danger">{failure}</Notice>}
      {props.children(form, (name) => form.getFieldState(name, form.formState).error?.message)}
      <Button
        type="submit"
        variant={props.submitVariant}
        disabled={form.formState.isSubmitting}
        className="justify-self-start"
      >
        {form.formState.isSubmitting ? "Please wait…" : props.submitLabel}
      </Button>
    </form>
  );
}
