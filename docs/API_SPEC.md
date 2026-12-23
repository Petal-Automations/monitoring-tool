# API

Base path: `/api/v1`. The exact schema is in [openapi.json](openapi.json). A development server
also shows it at `/api/docs`; staging and production do not.

## Conventions

- **Authentication.** Send `Authorization: Bearer <access token>`. Tokens last 10 minutes.
  `POST /auth/refresh` renews them with the refresh cookie.
- **Organization.** Endpoints outside `/organizations/{id}` need the `X-Organization-ID` header.
- **Errors.** `{"error": {"code", "message", "request_id", "details"}}`. `details` lists invalid
  fields. An ID from another tenant answers 404, like one that does not exist.
- **Lists.** `page` and `page_size` (at most 100) in, `items`, `total`, `page` and `page_size` out.
- **Limits of the plan.** 403 `subscription_ended` or `plan_feature`, and 409 `seat_limit`.
- **Platform area.** `/admin/*` takes no organization header. It answers 404 to everyone else, and 403 `sign_in_again` after 12 hours.
- **Support access.** During one, `GET` works with the permissions in `/auth/me`, and everything else answers 403.
- **Rate limits.** Status 429 with `Retry-After`.

## Implemented

| Endpoint | Permission |
|---|---|
| `POST /auth/register`, `/auth/verify-email`, `/auth/resend-verification` | Public |
| `POST /auth/login`, `/auth/refresh`, `/auth/forgot-password`, `/auth/reset-password` | Public |
| `POST /auth/logout`, `/auth/change-password`, `GET /auth/me` | Signed in |
| `GET /auth/second-factor`, `POST /auth/second-factor/setup`, `/confirm`, `/recovery-codes`, `/turn-off` | Signed in. `/auth/login` answers 401 `second_factor_needed` until the body has a `code` |
| `POST /auth/delete-account` | Signed in, with the password, and the code if the second step is on |
| `GET /auth/sessions`, `DELETE /auth/sessions/{id}` | Signed in |
| `GET, POST /organizations` | Signed in |
| `GET /organizations/{id}`, `GET /organizations/{id}/settings` | `organization.read` |
| `PATCH /organizations/{id}`, `PATCH /organizations/{id}/settings` | `organization.update` |
| `POST, DELETE /organizations/{id}/deletion` | Owners, with the name and the password. Deleted after 14 days |
| `GET /members` | `members.read` |
| `PATCH, DELETE /members/{id}` | `members.manage` |
| `GET /roles`, `GET /roles/permissions` | `roles.read` |
| `POST /roles`, `PATCH, DELETE /roles/{id}` | `roles.manage` |
| `GET /audit-logs` | `audit.read` |
| `GET /departments`, `/locations`, `/teams`, `/schedules`, `/holidays` | `organization.read` |
| `POST` on those, `PATCH` and `DELETE` on one of them (a holiday has no `PATCH`) | `structure.manage` |
| `GET /employees`, `GET /employees/{id}` | `employees.read` |
| `POST /employees`, `PATCH, DELETE /employees/{id}` | `employees.manage` and `employees.read_all` |
| `POST, DELETE /employees/{id}/erasure` | `employees.manage` and `employees.read_all`, with the name. Erased after 7 days |
| `POST /employees/invitations` | `members.invite` |
| `POST /invitations/preview`, `/invitations/accept` | Public, with the emailed token |
| `GET /devices`, `GET /devices/{id}` | `devices.read` |
| `POST /devices/enrollments`, `POST /devices/setup-file`, `POST /devices/{id}/revoke` | `devices.manage` |
| `POST /devices/enroll/preview`, `/devices/enroll` | Public, with the token from the link |
| `POST /devices/{id}/heartbeat`, `/events`, `/activity`, `/notice`, `/credentials` | Device credential |
| `GET /devices/{id}/policy` | Device credential |
| `GET /policies`, `GET /policies/{id}` | `policies.read` |
| `POST /policies`, `PATCH, DELETE /policies/{id}` | `policies.manage` |
| `POST /policies/{id}/assign` | `policies.manage` and `employees.read_all` |
| `GET /attendance`, `/attendance/summary`, `/attendance/{employee_id}`, `GET /leave` | `attendance.read` |
| `POST /attendance/adjustments`, `POST /leave`, `DELETE /leave/{id}` | `attendance.manage` |
| `GET /activity/timeline`, `/activity/applications`, `/activity/websites` | `activity.read` |
| `GET /analytics/attendance`, `/analytics/groups` | `attendance.read` |
| `GET /analytics/usage`, `/analytics/categories`, `GET /categories`, `/categories/rules` | `activity.read` |
| `POST /categories`, `PATCH, DELETE /categories/{id}`, `POST /categories/rules` | `categories.manage` |
| `GET, POST /reports`, `POST /reports/{id}/download`, `DELETE /reports/{id}` | `reports.create`, and the permission for the data. Only one's own reports |
| `GET /ai/settings` | `ai.use` |
| `PATCH /ai/settings` | `ai.manage` |
| `GET, POST /ai/insights`, `GET, DELETE /ai/insights/{id}` | `ai.use` and `attendance.read`. Only one's own. Categories and programs also need `activity.read` |
| `GET /billing/plans` | Public |
| `GET /billing/subscription`, `/billing/invoices` | `billing.read` |
| `POST /billing/quote`, `/billing/checkout`, `/billing/cancel` | `billing.manage` |
| `POST /billing/webhooks/{provider}` | Public, with the signature of the provider |
| `GET, POST /report-schedules`, `DELETE /report-schedules/{id}` | `reports.create`, and the permission for the data. Only one's own |
| `GET /notifications`, `POST /notifications/read`, `GET, PATCH /notifications/settings` | `organization.read`. Only one's own |
| `GET /support-access`, `POST /support-access/{id}` | `support.manage` |
| `GET /admin/overview`, `/admin/system-health`, `/admin/organizations`, `/admin/organizations/{id}`, `/admin/plans`, `/admin/users`, `/admin/audit-logs` | Staff of the platform |
| `PATCH /admin/organizations/{id}`, `POST /admin/organizations/{id}/plan`, `/plan/end`, `/support-access` | Staff of the platform, with a reason |
| `POST /admin/plans`, `PATCH /admin/plans/{key}`, `POST /admin/plans/{key}/prices`, `PATCH /admin/users/{id}` | Staff of the platform |
| `GET /live`, WebSocket `/live/changes` | `activity.read` |
| `GET /screenshots`, `GET /screenshots/{id}`, `POST /screenshots/open` | `screenshots.read` |
| `DELETE /screenshots/{id}` | `screenshots.delete` |
| `POST /devices/{id}/screenshots`, `POST /devices/{id}/screenshots/{id}/stored` | Device credential |
| `GET /employee/screenshots`, `GET /employee/screenshots/{id}`, `POST /employee/screenshots/open` | Own employee record |
| `GET /employee/dashboard`, `/employee/monitoring-status`, `/employee/devices`, `/employee/attendance`, `/employee/activity`, `/employee/live`, `/employee/export` | Own employee record |

In `GET /live`, attendance is null without `attendance.read`. `GET /devices?status=problems` lists computers
that report a problem, and `GET /audit-logs?target_id=` the entries about one record.

Without `employees.read_all`, a caller sees only employees in the teams they lead, and any other
employee answers 404. The same limit applies to their computers, attendance, leave,
activity, live state and screenshots. `DELETE /employees/{id}` deactivates: it ends access and keeps the record.

### Live changes

Browsers cannot send headers with a WebSocket, so the first message is
`{"token": "<access token>", "organization_id": "<id>"}`. A token never belongs in the address. The server
answers with these words, and none of them contains data:

- `ready`: from now on, changes are reported. Load `GET /live` again.
- `changed`: somebody in the organization started or stopped working. Load `GET /live` again.
- `here`: nothing happened for 20 seconds. After 45 seconds without any word, the connection is dead.

It closes with 4400 for a wrong first message, 4401 for a token that is no longer valid, 4403 or 4404 without
access, 4429 after too many connections, and 1013 when the server is busy. The server checks the token and
the permission again every minute. Load `GET /live` every 30 seconds as well: a computer that falls silent
causes no change.

When the database, Redis or the storage does not answer, the API answers 503 with the code `unavailable` and `Retry-After`. Nothing was
stored then, and the same request can be sent again.

`/health/live`, `/health/ready` and `/metrics` are outside `/api` and are not routed publicly.

## Planned, and changes from the brief

The other endpoints in the brief arrive with their phases. These differ:

- An organization's audit log is `GET /audit-logs`. `/admin/*` is reserved for platform
  administrators, so that a tenant role can never match a platform route.
- Employees have their own endpoints under `/employees`. A member is a person who can sign in,
  and an employee is a person whose work is recorded. One person can be either or both.
- An employee can use several computers, so the endpoint is `/employee/devices` and returns a list.
- There is no `PATCH /devices/{id}/policy`. A policy belongs to employees and teams, and a device follows
  the policy of its employee.
- `POST /screenshots/open` returns the addresses of pictures, and records each as opened. No list ever
  contains an address.
- The brief's `/reports/attendance`, `/reports/activity` and similar are one `POST /reports` with a `kind`. It answers
  202, and `GET /reports` shows when the file is ready.
- `POST /ai/insights` takes a question or the days of a summary and answers 202. `GET /ai/insights/{id}` has the text
  when its status is `ready`.
- `POST /billing/checkout` answers with the address of a payment page. It never changes the plan.
- `POST /policies/{id}/assign` replaces the teams and employees of that policy.
