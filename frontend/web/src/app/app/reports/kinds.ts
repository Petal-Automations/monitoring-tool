import type { Permission, Report } from "@/lib/api";

type Kind = { label: string; about: string; permission: Permission };

export const KINDS: Record<Report["kind"], Kind> = {
  attendance: {
    label: "Attendance",
    about: "Each person's days, with first and last activity, breaks and late arrivals.",
    permission: "attendance.read",
  },
  working_hours: {
    label: "Working hours",
    about: "Planned and worked hours of each person in the period.",
    permission: "attendance.read",
  },
  active_idle: {
    label: "Active and idle time",
    about: "Time with and without keyboard or mouse input, for each person.",
    permission: "attendance.read",
  },
  overtime: {
    label: "Overtime",
    about: "Days on which someone worked longer than planned.",
    permission: "attendance.read",
  },
  teams: {
    label: "Teams",
    about: "Attendance and hours of each team.",
    permission: "attendance.read",
  },
  departments: {
    label: "Departments",
    about: "Attendance and hours of each department.",
    permission: "attendance.read",
  },
  applications: {
    label: "Programs",
    about: "How long each program was in front, with its category.",
    permission: "activity.read",
  },
  websites: {
    label: "Websites",
    about: "How long each website was in front, with its category.",
    permission: "activity.read",
  },
  screenshots: {
    label: "Screenshots",
    about: "A list of the pictures and how often they were opened, without the pictures.",
    permission: "screenshots.read",
  },
  devices: {
    label: "Computers",
    about: "The status of every linked computer at this moment.",
    permission: "devices.read",
  },
  subscription: {
    label: "Subscription usage",
    about: "Active employees, seats and storage of the whole organization on each day.",
    permission: "billing.read",
  },
};

export const ERRORS: Record<string, string> = {
  too_many_rows: "Too many rows. Choose fewer days or one team, or CSV instead of PDF.",
  took_too_long: "It took too long. Choose fewer days or one team.",
  permission_denied: "You may no longer see this data.",
  unavailable: "The report service was not reachable. Please try again.",
};
