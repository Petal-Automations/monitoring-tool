"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { toast } from "sonner";
import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

const PATH = "/auth/second-factor";
const password = z.string().min(1, "Enter your password");
const code = z.string().trim().min(6, "Enter the code");

type Action = "setup" | "recovery-codes" | "turn-off";
type Codes = Schemas["RecoveryCodesOut"];

const TITLES: Record<Action, string> = {
  setup: "Set up the second step",
  "recovery-codes": "New recovery codes",
  "turn-off": "Turn off the second step",
};

export function useSecondFactor() {
  return useQuery({
    queryKey: ["second-factor"],
    queryFn: () => api<Schemas["SecondFactorOut"]>(PATH),
  });
}

export function SecondFactor() {
  const queryClient = useQueryClient();
  const state = useSecondFactor();
  const [action, setAction] = useState<Action | null>(null);
  const [setup, setSetup] = useState<Schemas["SecondFactorSetupOut"] | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  function close() {
    setAction(null);
    setSetup(null);
    setCodes(null);
  }

  async function changed() {
    await Promise.all(
      ["second-factor", "me", "sessions"].map((key) =>
        queryClient.invalidateQueries({ queryKey: [key] }),
      ),
    );
  }

  const enabledAt = state.data?.enabled_at;
  const left = state.data?.recovery_codes_left ?? 0;

  return (
    <Panel className="p-6">
      <h2 className="mb-2 text-lg font-semibold tracking-tight">Second step for sign-in</h2>
      {state.isError && <Notice tone="danger">{state.error.message}</Notice>}
      {state.data && !enabledAt && (
        <>
          <p className="mb-5 text-muted">
            Off. With it, signing in also needs a code from an app on your phone, so a stolen
            password is not enough.
          </p>
          <Button onClick={() => setAction("setup")}>Set up</Button>
        </>
      )}
      {enabledAt && (
        <>
          <p className="mb-5 text-muted">
            On since {formatDateTime(enabledAt)}. {left} of 10 recovery codes left.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button variant="secondary" onClick={() => setAction("recovery-codes")}>
              New recovery codes
            </Button>
            <Button variant="secondary" onClick={() => setAction("turn-off")}>
              Turn off
            </Button>
          </div>
        </>
      )}

      <Dialog
        open={action !== null}
        onOpenChange={(open) => !open && close()}
        title={codes ? "Your recovery codes" : action ? TITLES[action] : ""}
        description={
          codes
            ? "Keep them in a safe place, not on your phone. Each one signs you in once without the app. You cannot see them again."
            : setup
              ? "Scan the picture with an authenticator app, then enter the 6 digits that it shows."
              : action === "setup"
                ? "First enter your password again."
                : "Enter your password and a code from your app or a recovery code."
        }
      >
        {codes ? (
          <>
            <ul aria-label="Recovery codes" className="grid gap-1 font-mono sm:grid-cols-2">
              {codes.map((value) => (
                <li key={value}>{value}</li>
              ))}
            </ul>
            <div className="mt-6 flex flex-wrap gap-3">
              <Button onClick={close}>I have saved them</Button>
              <Button
                variant="secondary"
                onClick={() =>
                  navigator.clipboard.writeText(codes.join("\n")).then(
                    () => toast.success("Copied"),
                    () => toast.error("Your browser did not allow copying. Select the codes."),
                  )
                }
              >
                Copy
              </Button>
            </div>
          </>
        ) : setup ? (
          <>
            <div className="mb-3 flex justify-center">
              <QRCodeSVG value={setup.address} size={200} marginSize={4} title="Picture to scan" />
            </div>
            <p className="mb-5 text-sm text-muted">
              Or enter this key by hand:{" "}
              <span className="font-mono text-ink [overflow-wrap:anywhere]">{setup.secret}</span>
            </p>
            <ApiForm
              key="confirm"
              schema={z.object({ code })}
              defaults={{ code: "" }}
              submitLabel="Turn on"
              onSubmit={async (values) => {
                const answer = await api<Codes>(`${PATH}/confirm`, {
                  method: "POST",
                  body: values,
                });
                setCodes(answer.recovery_codes);
                await changed();
              }}
            >
              {(form, error) => (
                <TextField
                  label="Code"
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  error={error("code")}
                  {...form.register("code")}
                />
              )}
            </ApiForm>
          </>
        ) : action === "setup" ? (
          <ApiForm
            key="setup"
            schema={z.object({ password })}
            defaults={{ password: "" }}
            submitLabel="Continue"
            onSubmit={async (values) =>
              setSetup(await api(`${PATH}/setup`, { method: "POST", body: values }))
            }
          >
            {(form, error) => (
              <TextField
                label="Password"
                type="password"
                autoComplete="current-password"
                error={error("password")}
                {...form.register("password")}
              />
            )}
          </ApiForm>
        ) : (
          action && (
            <ApiForm
              key={action}
              schema={z.object({ password, code })}
              defaults={{ password: "", code: "" }}
              submitLabel={action === "turn-off" ? "Turn off" : "Make new codes"}
              onSubmit={async (values) => {
                const answer = await api<Codes | undefined>(`${PATH}/${action}`, {
                  method: "POST",
                  body: values,
                });
                if (answer) setCodes(answer.recovery_codes);
                else {
                  close();
                  toast.success("The second step is off");
                }
                await changed();
              }}
            >
              {(form, error) => (
                <>
                  <TextField
                    label="Password"
                    type="password"
                    autoComplete="current-password"
                    error={error("password")}
                    {...form.register("password")}
                  />
                  <TextField
                    label="Code"
                    autoComplete="one-time-code"
                    error={error("code")}
                    {...form.register("code")}
                  />
                </>
              )}
            </ApiForm>
          )
        )}
      </Dialog>
    </Panel>
  );
}
