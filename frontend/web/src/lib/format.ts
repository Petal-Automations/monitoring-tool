import type { AuditLog } from "./api";

export function formatDateTime(iso: string, timeZone?: string) {
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone,
  }).format(new Date(iso));
}

const ACTIONS: Record<string, string> = {
  "organization.created": "Created the organization",
  "organization.updated": "Renamed the organization",
  "organization.settings_updated": "Changed organization settings",
  "member.role_changed": "Changed a member's role",
  "member.removed": "Removed a member",
  "role.created": "Created a role",
  "role.updated": "Changed a role",
  "role.deleted": "Deleted a role",
};

export const AUDIT_ACTIONS = Object.keys(ACTIONS);

export function describeAction(action: string) {
  return ACTIONS[action] ?? action;
}

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "not set";
  return Array.isArray(value) ? value.join(", ") || "none" : String(value);
}

/** Turns the stored change record into short lines, such as "timezone: UTC to Asia/Kolkata". */
export function describeDetails(details: AuditLog["details"]): string[] {
  return Object.entries(details).map(([field, value]) => {
    const label = field.replaceAll("_", " ");
    if (value && typeof value === "object" && "to" in value) {
      const change = value as { from?: unknown; to?: unknown };
      return `${label}: ${show(change.from)} to ${show(change.to)}`;
    }
    return `${label}: ${show(value)}`;
  });
}
