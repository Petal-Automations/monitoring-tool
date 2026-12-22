"use client";

import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import type { Device, Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useOrgAction, useOrgQuery } from "@/lib/use-org";

type Detail = Schemas["DeviceDetail"];

export const ISSUES: Record<Device["issues"][number], { title: string; help: string }> = {
  clock_wrong: {
    title: "Wrong clock",
    help: "The computer's clock is more than 5 minutes off. Reported times are corrected.",
  },
  events_waiting: {
    title: "Events waiting",
    help: "Many events are still stored on the computer and will arrive later.",
  },
  events_lost: {
    title: "Events lost",
    help: "The agent could not keep or send some events, so its history has gaps.",
  },
  agent_error: {
    title: "Agent problem",
    help: "The agent reported a problem at its last contact. Its log on the computer has details.",
  },
  notice_waiting: {
    title: "Notice not accepted",
    help: "What is recorded has changed. Activity is not recorded until the employee accepts it on the computer.",
  },
};

const EVENTS: Record<Detail["events"][number]["kind"], string> = {
  computer_started: "Computer started",
  computer_stopping: "Computer shut down",
  session_ending: "Signed out of Windows",
  agent_started: "Agent started",
  agent_stopped: "Agent stopped by the user",
  agent_interrupted: "Agent ended unexpectedly",
};

/** Merges both histories. A change at the same moment as an event comes after it. */
function history(device: Detail) {
  return [
    ...device.events.map((e) => ({ at: e.occurred_at, text: EVENTS[e.kind] })),
    ...device.status_changes.map((c) => ({
      at: c.at,
      text: c.status === "online" ? "Connected" : "Connection lost",
    })),
  ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

export function DeviceDialog(props: { id: string; canManage: boolean; onClose: () => void }) {
  const device = useOrgQuery<Detail>(`/devices/${props.id}`);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && props.onClose()}
      title={device.data?.name ?? "Computer"}
      description={device.data ? `Linked to ${device.data.employee_name}` : ""}
    >
      <LoadState query={device}>
        {(data) => (
          <div className="grid gap-5">
            {data.issues.map((issue) => (
              <Notice key={issue} tone="danger">
                {ISSUES[issue].help}
              </Notice>
            ))}
            <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5">
              {[
                ["Windows", data.os_version],
                ["Agent version", data.agent_version],
                ["Linked", formatDateTime(data.enrolled_at)],
                ["Last contact", formatDateTime(data.last_seen_at)],
                ...(data.revoked_at ? [["Revoked", formatDateTime(data.revoked_at)]] : []),
              ].map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="text-muted">{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            <section>
              <h3 className="mb-2 font-semibold">Recent history</h3>
              <ul className="grid max-h-60 gap-1 overflow-y-auto" tabIndex={0}>
                {history(data).map((entry, i) => (
                  <li key={i} className="flex justify-between gap-4">
                    <span>{entry.text}</span>
                    <span className="tabular-nums text-muted">{formatDateTime(entry.at)}</span>
                  </li>
                ))}
              </ul>
            </section>
            {props.canManage && data.status !== "revoked" && (
              <Revoke device={data} onDone={props.onClose} />
            )}
          </div>
        )}
      </LoadState>
    </Dialog>
  );
}

function Revoke({ device, onDone }: { device: Detail; onDone: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const revoke = useOrgAction(onDone);
  if (!confirming) {
    return (
      <Button
        variant="secondary"
        className="justify-self-start"
        onClick={() => setConfirming(true)}
      >
        Revoke…
      </Button>
    );
  }
  return (
    <div className="grid gap-3 border-t border-line pt-5">
      <p>
        The agent on {device.name} stops recording and deletes its saved data. The history here
        stays. Linking the computer again needs a new link.
      </p>
      <div className="flex gap-2">
        <Button
          variant="danger"
          disabled={revoke.isPending}
          onClick={() =>
            revoke.mutate({
              method: "POST",
              path: `/devices/${device.id}/revoke`,
              message: `${device.name} revoked`,
            })
          }
        >
          Revoke computer
        </Button>
        <Button variant="secondary" onClick={() => setConfirming(false)}>
          Keep linked
        </Button>
      </div>
    </div>
  );
}
