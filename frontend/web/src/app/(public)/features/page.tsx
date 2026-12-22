import type { Metadata } from "next";

import { PublicPage, PublicRows } from "@/components/public-page";

export const metadata: Metadata = {
  title: "Features",
  description: "What WorkPulse AI does for managers and employees.",
};

const ROWS = [
  {
    title: "Attendance",
    points: [
      "Start of work, end of work, breaks, late arrivals and overtime, worked out from the schedule of each team.",
      "Leave, holidays and corrections with a reason. The first value stays visible.",
    ],
  },
  {
    title: "Activity",
    points: [
      "Active, idle and break time are separate, and time without a connection is shown as such.",
      "The programs in use, and the domains of websites without the address of the page. You decide which ones count as productive, for each team.",
    ],
  },
  {
    title: "Screenshots",
    points: [
      "Off until a policy turns them on, at an interval that you choose, with programs and websites that are never pictured.",
      "Kept in private storage. Every look at a picture is recorded, and the employee sees who looked.",
    ],
  },
  {
    title: "Live view",
    points: [
      "Who is working, on a break or away right now. It shows states and never a live picture of the screen.",
    ],
  },
  {
    title: "Reports",
    points: [
      "Attendance, activity, programs and websites as CSV, Excel or PDF, once or on a schedule.",
    ],
  },
  {
    title: "AI summaries",
    points: [
      "Optional, and off until an owner turns them on. They use only records that the reader may already see, and name their sources.",
      "They are no basis for decisions about the job or pay of a person.",
    ],
  },
  {
    title: "For employees",
    points: [
      "Their own page with the same times, programs and pictures that their managers see, and a download of all of it.",
      "The desktop app shows the state at all times and has a button for breaks.",
    ],
  },
  {
    title: "For administrators",
    points: [
      "Departments, teams, locations and roles, with managers who see only their own teams.",
      "An audit log, notifications, and deletion of old data after a time that you choose.",
    ],
  },
];

export default function Page() {
  return (
    <PublicPage
      title="Features"
      intro="Your policy switches each kind of recording on. A new organization starts with all of them off."
    >
      <PublicRows rows={ROWS} />
    </PublicPage>
  );
}
