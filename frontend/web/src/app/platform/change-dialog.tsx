"use client";

import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { ApiError } from "@/lib/api";
import type { Change } from "@/lib/use-org";
import { usePlatformChange } from "@/lib/use-platform";

type Props = {
  title: string;
  description: string;
  confirm: string;
  danger?: boolean;
  wide?: boolean;
  /** Asks why, and says who can read the answer. */
  askReason?: "organization" | "staff";
  change: (reason: string) => Change & { message: string };
  children?: ReactNode | ((errors: Record<string, string>) => ReactNode);
  onClose: () => void;
};

export function ChangeDialog(props: Props) {
  const [reason, setReason] = useState("");
  const save = usePlatformChange(props.onClose);
  const errors = save.error instanceof ApiError ? save.error.fields : {};
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title={props.title}
      description={props.description}
      wide={props.wide}
    >
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate(props.change(reason.trim()));
        }}
      >
        {typeof props.children === "function" ? props.children(errors) : props.children}
        {props.askReason && (
          <TextField
            label="Reason"
            required
            minLength={5}
            maxLength={500}
            value={reason}
            error={errors.reason}
            hint={
              props.askReason === "organization"
                ? "The organization can read it in its audit log."
                : "It is kept in the history of the platform."
            }
            onChange={(event) => setReason(event.target.value)}
          />
        )}
        {save.isError && <Notice tone="danger">{save.error.message}</Notice>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={props.onClose}>
            Close
          </Button>
          <Button
            type="submit"
            variant={props.danger ? "danger" : "primary"}
            disabled={save.isPending}
          >
            {props.confirm}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
