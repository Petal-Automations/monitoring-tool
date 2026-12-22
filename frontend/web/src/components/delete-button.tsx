"use client";

import { useState } from "react";

import { useOrgAction } from "@/lib/use-org";
import { Button } from "./ui/button";

/** Asks once more in place before it deletes. */
export function DeleteButton({
  path,
  label,
  message,
  onDone,
}: {
  path: string;
  label: string;
  message: string;
  onDone?: () => void;
}) {
  const [armed, setArmed] = useState(false);
  const remove = useOrgAction(onDone);
  if (!armed) {
    return (
      <Button variant="secondary" size="sm" aria-label={label} onClick={() => setArmed(true)}>
        Delete
      </Button>
    );
  }
  return (
    <Button
      variant="danger"
      size="sm"
      autoFocus
      aria-label={`Confirm: ${label}`}
      disabled={remove.isPending}
      onBlur={() => setArmed(false)}
      onClick={() =>
        remove.mutate({ method: "DELETE", path, message }, { onSettled: () => setArmed(false) })
      }
    >
      Confirm
    </Button>
  );
}
