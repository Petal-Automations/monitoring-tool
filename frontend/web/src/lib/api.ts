import type { components } from "./api-schema";

export type Schemas = components["schemas"];
export type Me = Schemas["MeOut"];
export type Membership = Schemas["MembershipOut"];
export type Permission = Schemas["Permission"];
export type Member = Schemas["MemberOut"];
export type Role = Schemas["RoleOut"];
export type AuditLog = Schemas["AuditLogOut"];
export type OrgSettings = Schemas["SettingsOut"];
export type SessionInfo = Schemas["SessionOut"];
export type AttendanceSummary = Schemas["AttendanceSummary"];
export type Employee = Schemas["EmployeeOut"];
export type Department = Schemas["DepartmentOut"];
export type Team = Schemas["TeamOut"];
export type Location = Schemas["LocationOut"];
export type Schedule = Schemas["ScheduleOut"];
export type ScheduleDay = Schemas["ScheduleDay"];
export type Device = Schemas["DeviceOut"];
export type Holiday = Schemas["HolidayOut"];
export type Policy = Schemas["PolicyOut"];
export type AttendanceDay = Schemas["AttendanceDay"];
export type Leave = Schemas["LeaveOut"];
export type Timeline = Schemas["Timeline"];
export type UsageTotal = Schemas["UsageTotal"];
export type Screenshot = Schemas["ScreenshotOut"];
export type ScreenshotPage = Schemas["ScreenshotPage"];

export type Metrics = Schemas["MetricsOut"];
export type AttendanceAnalytics = Schemas["AttendanceAnalytics"];
export type GroupMetrics = Schemas["GroupMetrics"];
export type CategoryTotal = Schemas["CategoryTotal"];
export type UsageAnalytics = Schemas["UsageAnalytics"];
export type Category = Schemas["CategoryOut"];
export type CategoryRule = Schemas["RuleOut"];
export type Report = Schemas["ReportOut"];
export type AiSettings = Schemas["AiSettingsOut"];
export type Insight = Schemas["InsightOut"];
export type InsightDetail = Schemas["InsightDetail"];
export type AiResult = Schemas["Result"];

export type LivePerson = Schemas["LivePerson"];
export type Live = Schemas["LiveOut"];

export type Notification = Schemas["NotificationOut"];
export type NotificationSetting = Schemas["NotificationSettingOut"];
export type ReportSchedule = Schemas["ReportScheduleOut"];
export type SupportAccess = Schemas["SupportOut"];

export type Page<T> = { items: T[]; total: number; page: number; page_size: number };

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// Held in memory only. The refresh token is an HttpOnly cookie that scripts cannot read.
let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;

/** For the live connection, which cannot send headers. */
export function currentAccessToken() {
  return accessToken;
}

export function setAccessToken(token: string | null) {
  accessToken = token;
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(`/api/v1${path}`, { ...init, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "network_error", "We could not reach WorkPulse. Check your connection.");
  }
}

async function toError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const error = body?.error;
  const fields: Record<string, string> = {};
  for (const d of error?.details ?? []) fields[d.field] = d.message;
  return new ApiError(
    response.status,
    error?.code ?? "http_error",
    error?.message ?? "Something went wrong. Please try again.",
    fields,
  );
}

/**
 * Exchange the refresh cookie for a new access token.
 *
 * The server revokes a session when a spent refresh token comes back, so only one exchange may run
 * at a time: the shared promise covers this tab and the Web Lock covers the other tabs.
 */
export function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    const exchange = async () => {
      const response = await send("/auth/refresh", { method: "POST" });
      if (response.status === 401) {
        accessToken = null;
        return false;
      }
      if (!response.ok) throw await toError(response);
      accessToken = (await response.json()).access_token;
      return true;
    };
    return navigator.locks ? navigator.locks.request("wp-refresh", exchange) : exchange();
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

type Options = {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  orgId?: string;
  query?: Record<string, string | number | undefined>;
};

async function request(path: string, options: Options): Promise<Response> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  const url = query.size ? `${path}?${query}` : path;

  const attempt = (token: string | null) =>
    send(url, {
      method: options.method ?? "GET",
      headers: {
        ...(token && { Authorization: `Bearer ${token}` }),
        ...(options.orgId && { "X-Organization-ID": options.orgId }),
        ...(options.body !== undefined && { "Content-Type": "application/json" }),
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });

  const used = accessToken;
  let response = await attempt(used);
  if (response.status === 401 && used) {
    // Another request may already have renewed the token while this one was in flight.
    const renewed = accessToken !== used && accessToken !== null ? true : await refreshSession();
    if (renewed) response = await attempt(accessToken);
  }
  if (!response.ok) throw await toError(response);
  return response;
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const response = await request(path, options);
  return response.status === 204 ? (undefined as T) : response.json();
}

/** For an answer that is a file and not JSON. */
export async function apiFile(path: string, options: Options = {}): Promise<Blob> {
  const response = await request(path, options);
  try {
    return await response.blob();
  } catch {
    throw new ApiError(0, "network_error", "The download was interrupted. Try again.");
  }
}
