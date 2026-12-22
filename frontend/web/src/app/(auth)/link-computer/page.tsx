"use client";

import { CopyLink } from "@/components/copy-link";
import { Notice } from "@/components/ui/feedback";
import { useLinkToken } from "@/lib/use-link-token";

/** The link is meant for the agent. This page helps someone who opened it in a browser. */
export default function LinkComputerPage() {
  const token = useLinkToken();
  return (
    <div className="grid gap-5">
      <h1 className="text-2xl font-semibold tracking-tight">Link your computer</h1>
      {token === null && (
        <Notice tone="danger">
          This link is incomplete. Ask your administrator for a new one.
        </Notice>
      )}
      {token && (
        <>
          <ol className="grid list-decimal gap-2 pl-5">
            <li>Install the WorkPulse agent on the Windows computer that you work on.</li>
            <li>Open WorkPulse from the Start menu and choose “Link this computer”.</li>
            <li>Paste the link below. You see what will be recorded before anything starts.</li>
          </ol>
          <CopyLink
            label="Your link"
            link={`${window.location.origin}/link-computer#token=${token}`}
          />
          <p className="text-sm text-muted">The link works once. Do not pass it on.</p>
        </>
      )}
    </div>
  );
}
