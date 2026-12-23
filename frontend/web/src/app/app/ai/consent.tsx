"use client";

import { Send, ShieldCheck } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import type { AiSettings } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useOrgAction } from "@/lib/use-org";

/** Nothing is sent before someone with the right to decide has read this and agreed. */
export function Consent({ settings }: { settings: AiSettings }) {
  const { can } = useSession();
  const change = useOrgAction();
  if (!settings.provider) {
    return (
      <Panel className="p-6">
        <h2 className="font-medium">No AI provider is set up</h2>
        <p className="mt-2 max-w-prose text-muted">
          Whoever runs this WorkPulse server has to enter a provider and its key first. Until then,
          nothing is sent anywhere.
        </p>
      </Panel>
    );
  }
  return (
    <Panel className="p-6" aria-label="Turn on AI">
      <h2 className="text-lg font-semibold tracking-tight">
        AI is turned off for your organization
      </h2>
      <p className="mt-2 max-w-prose">
        Summaries are written by {settings.provider_name}, a company outside WorkPulse. When someone
        asks for one, WorkPulse sends numbers about your organization there.
      </p>
      <Sent names={false} />
      <p className="mt-4 max-w-prose text-muted">
        Check first whether your agreements with employees and your privacy rules allow this.
      </p>
      {can("ai.manage") ? (
        <Button
          className="mt-4"
          disabled={change.isPending}
          onClick={() =>
            change.mutate({
              method: "PATCH",
              path: "/ai/settings",
              body: { enabled: true },
              message: "AI turned on",
            })
          }
        >
          Allow and turn on
        </Button>
      ) : (
        <p className="mt-4 font-medium">An administrator of your organization can turn it on.</p>
      )}
    </Panel>
  );
}

function Sent({ names }: { names: boolean }) {
  return (
    <dl className="mt-5 grid max-w-4xl gap-4 sm:grid-cols-2">
      <div className="rounded-xl bg-sunken p-4">
        <dt className="flex items-center gap-2 font-medium">
          <Send className="size-4 text-brand" aria-hidden />
          Sent
        </dt>
        <dd className="mt-1 text-muted">
          Attendance and hours as numbers, the names of teams, departments and categories
          {names && ", the names of programs and websites"}, and the question. Employees appear as
          codes such as Person_3.
        </dd>
      </div>
      <div className="rounded-xl bg-sunken p-4">
        <dt className="flex items-center gap-2 font-medium">
          <ShieldCheck className="size-4 text-good" aria-hidden />
          Never sent
        </dt>
        <dd className="mt-1 text-muted">
          Screenshots, names and email addresses of employees
          {!names && ", names of programs and websites"}, and anything that the person who asks
          cannot see. A name that is not in your employee list stays in the question.
        </dd>
      </div>
    </dl>
  );
}

export function WhatIsSent({ settings }: { settings: AiSettings }) {
  const { can } = useSession();
  const change = useOrgAction();
  const patch = (body: object, message: string) =>
    change.mutate({ method: "PATCH", path: "/ai/settings", body, message });
  const share = Math.round((100 * settings.tokens_this_month) / (settings.tokens_per_month || 1));
  return (
    <Panel className="p-5" aria-label="Privacy and limits">
      <h2 className="font-medium">What {settings.provider_name} receives</h2>
      <Sent names={settings.share_usage_names} />
      <p className="mt-4 text-sm text-muted">
        Your organization has used {share}% of its AI allowance for this month.
      </p>
      {can("ai.manage") && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-4">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="size-4 accent-brand"
              checked={settings.share_usage_names}
              disabled={change.isPending}
              onChange={(event) =>
                patch({ share_usage_names: event.target.checked }, "Setting saved")
              }
            />
            Also send the names of programs and websites
          </label>
          <Button
            variant="secondary"
            disabled={change.isPending}
            onClick={() => patch({ enabled: false }, "AI turned off")}
          >
            Turn AI off
          </Button>
        </div>
      )}
    </Panel>
  );
}
