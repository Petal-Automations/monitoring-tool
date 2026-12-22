import type { AuditLog } from "./api";

export function formatDateTime(iso: string, timeZone?: string) {
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone,
  }).format(new Date(iso));
}

export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

/** Formats a calendar date such as "2026-01-26", which has no time zone. */
export function formatDay(day: string) {
  return new Intl.DateTimeFormat("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));
}

type Hours = { start_time: string; end_time: string; break_minutes?: number };

/** "09:00 to 18:00, 60 min break". A shift that crosses midnight says so. */
export function describeHours(day: Hours) {
  const start = day.start_time.slice(0, 5);
  const end = day.end_time.slice(0, 5);
  const overnight = end <= start ? " next day" : "";
  const pause = day.break_minutes ? `, ${day.break_minutes} min break` : "";
  return `${start} to ${end}${overnight}${pause}`;
}

const ACTIONS: Record<string, string> = {
  "organization.created": "Created the organization",
  "organization.updated": "Renamed the organization",
  "organization.settings_updated": "Changed organization settings",
  "organization.deletion_scheduled": "Decided to delete the organization",
  "organization.deletion_cancelled": "Kept the organization after all",
  "member.role_changed": "Changed a member's role",
  "member.removed": "Removed a member",
  "role.created": "Created a role",
  "role.updated": "Changed a role",
  "role.deleted": "Deleted a role",
  "employee.created": "Added an employee",
  "employee.updated": "Changed an employee",
  "employee.deactivated": "Deactivated an employee",
  "employee.erasure_scheduled": "Decided to delete an employee's records",
  "employee.erasure_cancelled": "Kept an employee's records after all",
  "employee.erased": "Deleted an employee's records",
  "employee.invited": "Invited an employee",
  "employee.joined": "Accepted an invitation",
  "device.enrollment_created": "Created a link for a computer",
  "device.enrolled": "Linked a computer",
  "device.revoked": "Revoked a computer",
  "device.notice_accepted": "Accepted a monitoring notice",
  "policy.created": "Created a monitoring policy",
  "policy.updated": "Changed a monitoring policy",
  "policy.deleted": "Deleted a monitoring policy",
  "policy.assigned": "Assigned a monitoring policy",
  "attendance.adjusted": "Corrected attendance",
  "screenshot.deleted": "Deleted a screenshot",
  "category.created": "Created a category",
  "category.updated": "Changed a category",
  "category.deleted": "Deleted a category",
  "category.rule_changed": "Changed what is in a category",
  "report.created": "Made a report",
  "report.downloaded": "Downloaded a report",
  "report.deleted": "Deleted a report",
  "report.schedule_created": "Scheduled a report",
  "report.schedule_deleted": "Deleted a scheduled report",
  "support.allowed": "Allowed support access",
  "support.ended": "Refused or ended support access",
  "support.viewed": "Looked into the organization with support access",
  "platform.support_requested": "Asked for support access",
  "platform.organization_suspended": "Suspended the organization",
  "platform.organization_restored": "Ended the suspension of the organization",
  "platform.plan_given": "Gave the organization an individual plan",
  "platform.plan_ended": "Ended the individual plan or trial",
  "ai.settings_updated": "Changed the AI settings",
  "ai.requested": "Asked the AI for a text",
  "ai.deleted": "Deleted an AI text",
  "billing.checkout_started": "Opened a payment page",
  "billing.cancelled": "Cancelled the renewal of the subscription",
  "billing.subscription_changed": "Confirmed a change of the subscription",
  "billing.subscription_replaced": "Ended the previous subscription",
  "leave.created": "Added leave",
  "leave.deleted": "Deleted leave",
  "department.created": "Created a department",
  "department.updated": "Renamed a department",
  "department.deleted": "Deleted a department",
  "team.created": "Created a team",
  "team.updated": "Changed a team",
  "team.deleted": "Deleted a team",
  "location.created": "Created a location",
  "location.updated": "Changed a location",
  "location.deleted": "Deleted a location",
  "schedule.created": "Created a work schedule",
  "schedule.updated": "Changed a work schedule",
  "schedule.deleted": "Deleted a work schedule",
  "holiday.created": "Added a holiday",
  "holiday.deleted": "Deleted a holiday",
};

export const AUDIT_ACTIONS = Object.keys(ACTIONS);

export function describeAction(action: string) {
  return ACTIONS[action] ?? action;
}

/** Employees link computers and accept notices in the agent, where nobody is signed in. */
export function actorOf(entry: AuditLog) {
  if (entry.action.startsWith("platform.") || entry.action === "support.viewed") {
    return `${entry.actor_name ?? "Deleted user"}, WorkPulse staff`;
  }
  if (entry.actor_name) return entry.actor_name;
  if (entry.action.startsWith("billing.")) return "The payment provider";
  if (entry.action === "employee.erased") return "WorkPulse, after the waiting time";
  return ["device.enrolled", "device.notice_accepted"].includes(entry.action)
    ? "The employee, on the computer"
    : "Deleted user";
}

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "not set";
  if (value === true) return "yes";
  if (value === false) return "no";
  if (typeof value === "string" && /^\d{4}-\d\d-\d\dT/.test(value)) return formatDateTime(value);
  return Array.isArray(value) ? value.join(", ") || "none" : String(value);
}

/** Turns the stored change record into short lines, such as "timezone: UTC to Asia/Kolkata". */
export function describeDetails(details: AuditLog["details"]): string[] {
  return Object.entries(details).map(([field, value]) => {
    const label = field.replaceAll("_", " ");
    if (field === "page") return `page: ${show(value).replace("/api/v1/", "")}`;
    if (field === "days") return "working hours changed";
    if (["team_id", "department_id", "employee_id"].includes(field)) {
      return `one ${field.slice(0, -3)} only`;
    }
    // Leads are stored as IDs, which mean nothing to a reader.
    if (field === "leads") return "team leads changed";
    if (value && typeof value === "object" && "to" in value) {
      const change = value as { from?: unknown; to?: unknown };
      return `${label}: ${show(change.from)} to ${show(change.to)}`;
    }
    return `${label}: ${show(value)}`;
  });
}
