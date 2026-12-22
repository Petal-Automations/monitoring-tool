import type { Metadata } from "next";

import { PublicPage, PublicRows } from "@/components/public-page";

export const metadata: Metadata = {
  title: "Security and privacy",
  description: "What WorkPulse AI records, what it never records, and how the data is protected.",
};

const ROWS = [
  {
    title: "Never recorded",
    points: [
      "Keystrokes, passwords, the contents of forms, the camera and the microphone. There is no setting for any of them.",
      "Full website addresses. Only the domain is kept.",
    ],
  },
  {
    title: "Never hidden",
    points: [
      "The desktop app is always visible while it records. It has no hidden mode and cannot control a computer.",
    ],
  },
  {
    title: "Limited by default",
    points: [
      "Monitoring stops for breaks and outside the hours in the policy.",
      "Excluded programs and websites are filtered on the computer, before anything is sent.",
    ],
  },
  {
    title: "Separated organizations",
    points: [
      "Each request is checked against the membership of the person who sent it. The database enforces the same rule a second time.",
    ],
  },
  {
    title: "Protected accounts",
    points: [
      "Passwords are stored as Argon2 hashes. A second step with an authenticator app is available to everybody.",
      "People can see their own sessions and end them.",
    ],
  },
  {
    title: "Private pictures",
    points: [
      "Screenshots are in private storage. A link to one works for a short time, and only for people with permission.",
    ],
  },
  {
    title: "A trace for each access",
    points: [
      "Changes, exports and looks at pictures go into an audit log that nobody can edit.",
      "Our staff sees no employee data, unless your organization allows support access. It ends by itself and is recorded.",
    ],
  },
  {
    title: "Deletion",
    points: [
      "Scheduled jobs delete records and pictures after the time that you choose. You can erase a former employee or the whole organization.",
      "Backups keep deleted data until they expire themselves.",
    ],
  },
  {
    title: "External AI",
    points: [
      "Nothing goes to an AI provider unless an owner turns that on. Screenshots are never sent. Employees see on their page whether it is on.",
    ],
  },
  {
    title: "Not done yet",
    points: ["WorkPulse AI has no independent security audit and no certification so far."],
  },
];

export default function Page() {
  return (
    <PublicPage
      title="Security and privacy"
      intro="What the product does and does not do, in plain words. This is not legal advice, and using WorkPulse AI does not make an organization compliant."
    >
      <PublicRows rows={ROWS} />
    </PublicPage>
  );
}
