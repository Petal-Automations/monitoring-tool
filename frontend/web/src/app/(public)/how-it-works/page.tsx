import type { Metadata } from "next";

import { PublicPage, PublicRows } from "@/components/public-page";

export const metadata: Metadata = {
  title: "How it works",
  description: "From the first account to the first recorded day.",
};

const ROWS = [
  {
    title: "1. Create your organization",
    points: [
      "Register, confirm your email address, and enter your departments, teams and working hours.",
    ],
  },
  {
    title: "2. Invite your people",
    points: ["Each employee gets an invitation by email and chooses their own password."],
  },
  {
    title: "3. Write a policy",
    points: [
      "Choose what to record, for whom, and during which hours. Everything you leave off stays off.",
    ],
  },
  {
    title: "4. Install the Windows app",
    points: [
      "An administrator of the computer installs it. The employee links the computer with a code that works once.",
    ],
  },
  {
    title: "5. The employee reads and accepts",
    points: [
      "The app lists what will be recorded before it starts. When a policy changes that list, it asks again.",
    ],
  },
  {
    title: "6. Work",
    points: [
      "The app shows whether it records, is on a break or is outside working hours. Without a connection it keeps the records encrypted on the computer and sends them later.",
    ],
  },
  {
    title: "7. Look at the results",
    points: ['Managers see their own teams. Employees see their own records on "My work".'],
  },
];

export default function Page() {
  return (
    <PublicPage
      title="How it works"
      intro="Nothing is recorded before you have written a policy and the employee has read what it records."
    >
      <PublicRows rows={ROWS} />
    </PublicPage>
  );
}
