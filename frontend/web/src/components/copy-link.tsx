"use client";

import { useState } from "react";

import { Button } from "./ui/button";
import { TextField } from "./ui/field";

/** A link to pass on, with a copy button. The text can also be selected by hand. */
export function CopyLink({ label, link }: { label: string; link: string }) {
  const [state, setState] = useState<"ready" | "copied" | "failed">("ready");
  return (
    <div className="grid justify-items-start gap-3">
      <div className="w-full">
        <TextField
          label={label}
          readOnly
          value={link}
          onFocus={(event) => event.target.select()}
          hint={
            state === "failed" ? "The browser did not allow copying. Select and copy the text." : ""
          }
        />
      </div>
      <Button
        onClick={() =>
          navigator.clipboard.writeText(link).then(
            () => setState("copied"),
            () => setState("failed"),
          )
        }
      >
        {state === "copied" ? "Copied" : "Copy link"}
      </Button>
    </div>
  );
}
